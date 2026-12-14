'use client';

import { useConfirm } from '../../context/ConfirmContext';

import React, { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { EllipsisVertical, FilePenLine, KeyRound, PauseCircle, PlayCircle, ShieldCheck, Users, UserRoundCog } from 'lucide-react';
import type { ClientInfo, ClientStatus, SpokespersonCandidate } from '../../types/api';
import { ApiError } from '../../services/apiClient';
import { clientService } from '../../services/clientService';
import { normalizeClient, validateClient } from '../../services/clientRules';
import { ClientSpokespersonsView } from './ClientSpokespersonsView';
import { ClientRetentionPolicyView } from './ClientRetentionPolicyView';
import { LoadingView } from '../common/LoadingView';
import { EditorDialog } from '../common/EditorDialog';
import { PendingAccessView } from './PendingAccessView';
import { useI18n } from '../../context/I18nContext';
import { useDangerToast, useSuccessToast } from '../../context/ToastContext';

const statusLabels: Record<ClientStatus, string> = { active: 'Activo', suspended: 'Suspendido' };
const activationHint = 'El administrador cliente debe activar su acceso para ver o gestionar voceros.';

function errorMessage(cause: unknown, fallback: string): string {
  if (cause instanceof ApiError && cause.problem.status === 403) {
    return 'Tu usuario no tiene permisos para administrar clientes ni voceros.';
  }
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

interface SelectorProps {
  candidates: SpokespersonCandidate[];
  selected: string[];
  search: string;
  loading: boolean;
  error: string;
  disabled: boolean;
  searchId: string;
  onSearch: (value: string) => void;
  onToggle: (candidate: SpokespersonCandidate) => void;
  onRetry: () => void;
}

const SpokespersonSelector: React.FC<SelectorProps> = ({
  candidates, selected, search, loading, error, disabled, searchId, onSearch, onToggle, onRetry,
}) => {
  const filtered = useMemo(() => {
    const term = search.trim().toLocaleLowerCase('es');
    if (!term) return candidates;
    return candidates.filter(candidate =>
      candidate.displayName.toLocaleLowerCase('es').includes(term)
      || candidate.email.toLocaleLowerCase('es').includes(term));
  }, [candidates, search]);
  const availableCount = candidates.filter(candidate => candidate.linkState === 'available').length;

  return <div className="spokesperson-selector">
    <label htmlFor={searchId}>Buscar vocero por nombre o correo
      <input id={searchId} className="field" type="search" value={search} disabled={disabled || loading}
        onChange={event => onSearch(event.target.value)} placeholder="Nombre o correo" />
    </label>
    {loading ? <LoadingView title="Cargando voceros…" description="Buscando las cuentas disponibles para esta empresa." /> : error ? <div className="master-error" role="alert">
      <p>{error}</p><button type="button" className="btn ghost" disabled={disabled} onClick={onRetry}>Reintentar</button>
    </div> : candidates.length === 0 ? <p className="spokesperson-empty">No hay voceros existentes para seleccionar.</p> : <>
      {availableCount === 0 && <p className="spokesperson-empty" role="status">
        No hay voceros disponibles: todos los voceros existentes ya pertenecen a una empresa.
      </p>}
      <div className="spokesperson-options" aria-label="Voceros existentes">
        {filtered.length === 0 ? <p className="spokesperson-empty">No hay coincidencias para la búsqueda.</p> : filtered.map(candidate => {
          const linked = candidate.linkState === 'linked';
          const unavailable = candidate.linkState === 'assigned_elsewhere';
          const checked = linked || selected.includes(candidate.id);
          const explanation = linked
            ? 'Vinculado a esta empresa. La desvinculación no está disponible.'
            : unavailable
              ? `Pertenece a ${candidate.clientName || 'otra empresa'}; no se puede trasladar.`
              : 'Disponible para vincular.';
          return <label className={`spokesperson-option ${unavailable ? 'unavailable' : ''}`} key={candidate.id}>
            <input type="checkbox" checked={checked} disabled={disabled || linked || unavailable}
              onChange={() => onToggle(candidate)} />
            <span><strong>{candidate.displayName}</strong><span>{candidate.email}</span><small>{explanation}</small></span>
          </label>;
        })}
      </div>
    </>}
  </div>;
};

export const ClientManagerView: React.FC<{ initialSearch?: string }> = ({ initialSearch = '' }) => {
  const dialogTrigger = useRef<HTMLElement | null>(null);
  const confirmAction = useConfirm();
  const { t } = useI18n();
  const notifySuccess = useSuccessToast();
  const notifyDanger = useDangerToast();
  const [clients, setClients] = useState<ClientInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [editingClient, setEditingClient] = useState<ClientInfo | null>(null);
  const [filter, setFilter] = useState(initialSearch);
  const [page, setPage] = useState(1);
  const filteredClients = useMemo(() => clients.filter(client => client.name.toLocaleLowerCase('es').includes(filter.trim().toLocaleLowerCase('es'))), [clients, filter]);
  const pageCount = Math.max(1, Math.ceil(filteredClients.length / 10));
  const visibleClients = filteredClients.slice((page - 1) * 10, page * 10);

  const [status, setStatus] = useState<ClientStatus>('active');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [formCandidates, setFormCandidates] = useState<SpokespersonCandidate[]>([]);
  const [formCandidatesLoading, setFormCandidatesLoading] = useState(false);
  const [formCandidatesError, setFormCandidatesError] = useState('');
  const [formSearch, setFormSearch] = useState('');
  const [formSpokespersonIds, setFormSpokespersonIds] = useState<string[]>([]);
  const [managedClient, setManagedClient] = useState<ClientInfo | null>(null);
  const [viewedClient, setViewedClient] = useState<ClientInfo | null>(null);
  const [accessClient, setAccessClient] = useState<ClientInfo | null>(null);
  const [retentionClient, setRetentionClient] = useState<ClientInfo | null>(null);
  const [changingStatus, setChangingStatus] = useState(false);
  const [manageCandidates, setManageCandidates] = useState<SpokespersonCandidate[]>([]);
  const [manageCandidatesLoading, setManageCandidatesLoading] = useState(false);
  const [manageCandidatesError, setManageCandidatesError] = useState('');
  const [manageSearch, setManageSearch] = useState('');
  const [manageSpokespersonIds, setManageSpokespersonIds] = useState<string[]>([]);
  const [manageSaving, setManageSaving] = useState(false);
  const [manageError, setManageError] = useState('');

  useEffect(() => {
    if (!showForm && !editingClient && !managedClient && !saving && !manageSaving) dialogTrigger.current?.focus();
  }, [showForm, editingClient, managedClient, saving, manageSaving]);

  const load = useCallback(async () => {
    setLoading(true); setLoadError('');
    try { setClients(await clientService.list()); }
    catch (cause) { setLoadError(errorMessage(cause, 'No se pudo cargar la lista de clientes.')); }
    finally { setLoading(false); setHasLoaded(true); }
  }, []);

  const loadFormCandidates = useCallback(async () => {
    setFormCandidatesLoading(true); setFormCandidatesError('');
    try { setFormCandidates(await clientService.spokespersons()); }
    catch (cause) { setFormCandidatesError(errorMessage(cause, 'No se pudieron cargar los voceros.')); }
    finally { setFormCandidatesLoading(false); }
  }, []);

  const loadManageCandidates = useCallback(async (client: ClientInfo) => {
    setManageCandidatesLoading(true); setManageCandidatesError('');
    try {
      const items = await clientService.spokespersons(client.id);
      setManageCandidates(items);
      setManageSpokespersonIds(items.filter(item => item.linkState === 'linked').map(item => item.id));
    } catch (cause) {
      setManageCandidatesError(errorMessage(cause, 'No se pudieron cargar los voceros del cliente.'));
    } finally { setManageCandidatesLoading(false); }
  }, []);

  useEffect(() => {
    let active = true;
    clientService.list()
      .then(items => { if (active) setClients(items); })
      .catch(cause => {
        if (active) setLoadError(errorMessage(cause, 'No se pudo cargar la lista de clientes.'));
      })
      .finally(() => { if (active) { setLoading(false); setHasLoaded(true); } });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const closeMenus = (event: PointerEvent) => {
      if (event.target instanceof Element && event.target.closest('.client-menu')) return;
      document.querySelectorAll<HTMLDetailsElement>('.client-menu[open]').forEach(menu => { menu.open = false; });
    };
    document.addEventListener('pointerdown', closeMenus);
    return () => document.removeEventListener('pointerdown', closeMenus);
  }, []);

  const toggle = (candidate: SpokespersonCandidate, setter: React.Dispatch<React.SetStateAction<string[]>>) => {
    if (candidate.linkState !== 'available') return;
    setter(current => current.includes(candidate.id) ? current.filter(id => id !== candidate.id) : [...current, candidate.id]);
  };

  const openCreate = () => {
    setShowForm(true); setManagedClient(null); setEditingClient(null); setDescription(''); setFormError('');
    void loadFormCandidates();
  };

  const cancel = () => {
    setShowForm(false); setName(''); setDescription(''); setStatus('active'); setFormError(''); setFormSearch(''); setFormSpokespersonIds([]);
  };

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const validation = validateClient(name, status);
    if (validation) { setFormError(validation); return; }
    setSaving(true); setFormError('');
    try {
      const saved = await clientService.create({ ...normalizeClient(name, status, formSpokespersonIds), description: description.trim() || null });
      setClients(current => [...current, saved].sort((a, b) => a.name.localeCompare(b.name, 'es', { sensitivity: 'base' })));
      notifySuccess(`Cliente “${saved.name}” registrado correctamente${formSpokespersonIds.length ? ' con sus voceros' : ''}.`);
      cancel();
    } catch (cause) {
      setFormError(errorMessage(cause, 'No se pudo registrar el cliente. Inténtalo nuevamente.'));
    } finally { setSaving(false); }
  };

  const saveDescription = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editingClient) return;
    setSaving(true); setFormError('');
    try {
      const updated = await clientService.setDescription(editingClient.id, description.trim() || null);
      setClients(current => current.map(item => item.id === updated.id ? { ...item, description: updated.description } : item));
      setEditingClient(null); setDescription(''); notifySuccess('Descripción actualizada.');
    } catch (cause) { setFormError(errorMessage(cause, 'No se pudo actualizar la descripción.')); }
    finally { setSaving(false); }
  };

  const openManagement = (client: ClientInfo) => {
    if (client.hasActiveAdmin !== true) return;
    setShowForm(false); setManagedClient(client); setManageSearch(''); setManageError('');
    void loadManageCandidates(client);
  };

  const openSpokespersons = (client: ClientInfo) => {
    if (client.hasActiveAdmin !== true) return;
    setShowForm(false);
    setManagedClient(null);
    setViewedClient(client);
  };

  const saveManagement = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!managedClient) return;
    setManageSaving(true); setManageError('');
    try {
      await clientService.linkSpokespersons(managedClient.id, manageSpokespersonIds);
      await loadManageCandidates(managedClient);
      notifySuccess(`Voceros de “${managedClient.name}” actualizados correctamente.`);
    } catch (cause) {
      setManageError(errorMessage(cause, 'No se pudieron vincular los voceros.'));
    } finally { setManageSaving(false); }
  };

  const changeStatus = async (client: ClientInfo) => {
    const next = client.status === 'suspended' ? 'active' : 'suspended';
    if (!await confirmAction(next === 'suspended'
      ? `Suspender “${client.name}” bloqueará las solicitudes protegidas de sus usuarios, incluso con una sesión iniciada. ¿Continuar?`
      : `¿Reactivar “${client.name}”?`)) return;
    setChangingStatus(true); setLoadError('');
    try {
      const updated = await clientService.setStatus(client.id, next);
      setClients(current => current.map(item => item.id === updated.id ? { ...item, status: updated.status } : item));
      if (next === 'suspended') notifyDanger('Empresa suspendida.');
      else notifySuccess('Empresa reactivada.');
    } catch (cause) { setLoadError(errorMessage(cause, 'No se pudo cambiar el estado.')); }
    finally { setChangingStatus(false); }
  };

  if (accessClient) {
    return <PendingAccessView key={accessClient.id} client={accessClient} onBack={() => { setAccessClient(null); void load(); }} />;
  }
  if (retentionClient) {
    return <ClientRetentionPolicyView key={retentionClient.id} client={retentionClient} onBack={() => setRetentionClient(null)} />;
  }
  if (viewedClient) {
    return <ClientSpokespersonsView key={viewedClient.id} client={viewedClient} onBack={() => setViewedClient(null)} />;
  }

  if (loading && !hasLoaded) return <LoadingView title="Cargando usuarios clientes…" description="Buscando las empresas y sus administradores." />;

  return <div className="canvas-content">
    <div className="master-heading"><div><h2>Clientes</h2><p className="legend">Empresas registradas en VoxReady.</p></div>
      <button type="button" className="btn pri" disabled={showForm || saving} onClick={event => { dialogTrigger.current = event.currentTarget; openCreate(); }}>＋ Nuevo cliente</button></div>

    {showForm && <EditorDialog titleId="client-create-title" busy={saving} onClose={cancel} returnFocus={dialogTrigger.current}>
    <form className="card client-editor" onSubmit={save} noValidate>
      <div className="master-heading"><h3 id="client-create-title">Registrar cliente</h3></div>
      {formError && <p className="master-error" role="alert">{formError}</p>}
      <fieldset className="master-fieldset" disabled={saving}>
        <div className="client-form-grid">
          <label htmlFor="client-name">Nombre de la empresa *
            <input id="client-name" name="name" className="field" type="text" required maxLength={150} autoComplete="organization" autoFocus value={name} onChange={event => setName(event.target.value)} />
          </label>
          <label htmlFor="client-status">Estado *
            <select id="client-status" name="status" className="field" value={status} onChange={event => setStatus(event.target.value as ClientStatus)}>
              <option value="active">Activo</option><option value="suspended">Suspendido</option>
            </select>
          </label>
        </div>
        <label htmlFor="client-description">Descripción (opcional)
          <textarea id="client-description" className="field" maxLength={2000} value={description} onChange={event => setDescription(event.target.value)} />
        </label>
        <div className="client-spokespersons"><h4>Voceros (opcional)</h4>
          <p className="legend">Selecciona usuarios existentes sin empresa. No se crearán cuentas nuevas.</p>
          <SpokespersonSelector candidates={formCandidates} selected={formSpokespersonIds} search={formSearch} loading={formCandidatesLoading} error={formCandidatesError} disabled={saving} searchId="create-spokesperson-search" onSearch={setFormSearch} onToggle={candidate => toggle(candidate, setFormSpokespersonIds)} onRetry={() => void loadFormCandidates()} />
        </div>
        <div className="master-actions client-form-actions"><button type="button" className="btn" onClick={cancel}>Cancelar</button>
          <button type="submit" className="btn pri" disabled={saving}>{saving ? 'Guardando…' : 'Guardar'}</button></div>
      </fieldset>
    </form></EditorDialog>}

    {editingClient && <EditorDialog titleId="client-description-title" busy={saving} onClose={() => { setEditingClient(null); setDescription(''); }} returnFocus={dialogTrigger.current}>
    <form className="card client-editor" onSubmit={saveDescription}>
      <h3 id="client-description-title">Editar descripción de {editingClient.name}</h3>
      {formError && <p className="master-error" role="alert">{formError}</p>}
      <label>Descripción (opcional)<textarea className="field" maxLength={2000} value={description} onChange={event => setDescription(event.target.value)} /></label>
      <div className="master-actions"><button type="button" className="btn" disabled={saving} onClick={() => { setEditingClient(null); setDescription(''); }}>Cancelar</button>
        <button className="btn pri" disabled={saving} type="submit">Guardar</button></div>
    </form></EditorDialog>}

    {managedClient && <EditorDialog titleId="client-manage-title" busy={manageSaving} onClose={() => setManagedClient(null)} returnFocus={dialogTrigger.current}>
    <form className="card client-editor" onSubmit={saveManagement}>
      <div className="master-heading"><div><h3 id="client-manage-title">Gestionar voceros</h3><p className="legend">{managedClient.name}</p></div>
        <button type="button" className="btn ghost" disabled={manageSaving} onClick={() => setManagedClient(null)}>Cerrar</button></div>
      {manageError && <p className="master-error" role="alert">{manageError}</p>}
      <fieldset className="master-fieldset" disabled={manageSaving}>
        <SpokespersonSelector candidates={manageCandidates} selected={manageSpokespersonIds} search={manageSearch} loading={manageCandidatesLoading} error={manageCandidatesError} disabled={manageSaving} searchId="manage-spokesperson-search" onSearch={setManageSearch} onToggle={candidate => toggle(candidate, setManageSpokespersonIds)} onRetry={() => void loadManageCandidates(managedClient)} />
        <div className="master-actions client-form-actions"><button type="button" className="btn" onClick={() => setManagedClient(null)}>Cancelar</button>
          <button type="submit" className="btn pri" disabled={manageSaving || manageCandidatesLoading}>{manageSaving ? 'Guardando…' : 'Guardar vínculos'}</button></div>
      </fieldset>
    </form></EditorDialog>}

    <section className="card" aria-labelledby="client-list-title"><div className="master-heading"><h3 id="client-list-title">Empresas</h3>
      <button type="button" className="btn ghost" disabled={loading} onClick={() => void load()}>{loading ? 'Actualizando…' : 'Actualizar'}</button></div>
      <label htmlFor="client-filter">Buscar por nombre<input id="client-filter" className="field" type="search" value={filter} onChange={event => { setFilter(event.target.value); setPage(1); }} /></label>
      {loading ? <LoadingView title="Actualizando clientes…" description="Consultando las empresas y sus administradores." /> : loadError ? <div className="master-error" role="alert"><p>{loadError}</p><button type="button" className="btn ghost" onClick={() => void load()}>Reintentar</button></div>
        : filteredClients.length === 0 ? <p>No hay clientes que coincidan con la búsqueda.</p> : <div className="master-table-wrap client-table-wrap"><table className="master-table">
          <thead><tr><th>Nombre</th><th>Estado</th><th>Acciones</th></tr></thead><tbody>{visibleClients.map(client => <tr key={client.id}>
            <td>{client.name}{client.description && <p className="legend">{client.description}</p>}
              {client.hasActiveAdmin !== true && <p className="legend" id={`client-activation-${client.id}`}>{activationHint} Prepáralo en «Accesos pendientes».</p>}</td><td><span className={`client-status ${client.status ?? 'active'}`}>{statusLabels[client.status ?? 'active']}</span></td>
            <td><details name="client-actions" className="client-menu" onKeyDown={event => { if (event.key === 'Escape') { event.currentTarget.open = false; event.currentTarget.querySelector('summary')?.focus(); } }}><summary aria-label={`Acciones para ${client.name}`}><EllipsisVertical size={19} aria-hidden="true" /></summary><div className="client-menu-actions" onClick={event => { if ((event.target as HTMLElement).closest('button')) event.currentTarget.closest('details')?.removeAttribute('open'); }}>
              <button type="button" onClick={event => { dialogTrigger.current = event.currentTarget.closest('details')?.querySelector('summary') ?? null; setShowForm(false); setManagedClient(null); setEditingClient(client); setDescription(client.description || ''); setFormError(''); }}><FilePenLine size={16} aria-hidden="true" />Editar descripción</button>
              <button type="button" onClick={() => setAccessClient(client)}><KeyRound size={16} aria-hidden="true" />Accesos pendientes</button>
              <button type="button" onClick={() => { setShowForm(false); setManagedClient(null); setEditingClient(null); setRetentionClient(client); }}><ShieldCheck size={16} aria-hidden="true" />Política de retención</button>
              <button type="button" disabled={client.hasActiveAdmin !== true} aria-describedby={client.hasActiveAdmin !== true ? `client-activation-${client.id}` : undefined} onClick={() => openSpokespersons(client)}><Users size={16} aria-hidden="true" />{t.clientSpokespersons.view}</button>
              <button type="button" disabled={manageSaving || client.hasActiveAdmin !== true} aria-describedby={client.hasActiveAdmin !== true ? `client-activation-${client.id}` : undefined} onClick={event => { dialogTrigger.current = event.currentTarget.closest('details')?.querySelector('summary') ?? null; openManagement(client); }}><UserRoundCog size={16} aria-hidden="true" />Gestionar voceros</button>
              <button type="button" className={client.status === 'suspended' ? '' : 'client-menu-danger'} disabled={changingStatus} onClick={() => void changeStatus(client)}>{client.status === 'suspended' ? <PlayCircle size={16} aria-hidden="true" /> : <PauseCircle size={16} aria-hidden="true" />}{client.status === 'suspended' ? 'Reactivar' : 'Suspender'}</button>
            </div></details></td>
          </tr>)}</tbody></table></div>}
      {!loading && filteredClients.length > 0 && <nav aria-label="Páginas de clientes" className="master-actions"><button type="button" className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>Anterior</button><span>Página {page} de {pageCount} · {filteredClients.length} clientes</span><button type="button" className="btn" disabled={page >= pageCount} onClick={() => setPage(page + 1)}>Siguiente</button></nav>}
    </section>
  </div>;
};
