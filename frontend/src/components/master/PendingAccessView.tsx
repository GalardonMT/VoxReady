'use client';

import { useConfirm } from '../../context/ConfirmContext';

import React, { useEffect, useState } from 'react';
import { ArrowLeft, Clock3, Copy, KeyRound, Link2, ShieldCheck, UserPlus, UsersRound } from 'lucide-react';
import type { ClientInfo } from '../../types/api';
import { pendingAccessService, type PendingAccess, type PendingRole } from '../../services/pendingAccessService';
import { buildInvitationUrl, invitationOrigin } from '../../services/invitationUrl';
import { LoadingView } from '../common/LoadingView';
import { useSuccessToast, useToast } from '../../context/ToastContext';

const states = { pending: 'Sin enlace', invited: 'Enlace vigente', expired: 'Enlace vencido', activated: 'Activado' };

export function PendingAccessView({ client, onBack, initialRole = 'client_admin', backLabel = 'Volver a clientes' }: { client: ClientInfo; onBack: () => void; initialRole?: PendingRole; backLabel?: string }) {
  const confirmAction = useConfirm();
  const notifySuccess = useSuccessToast();
  const showToast = useToast();
  const [items, setItems] = useState<PendingAccess[]>([]);
  const [role, setRole] = useState<PendingRole>(initialRole);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(true);
  const [available, setAvailable] = useState(false);
  const [error, setError] = useState('');
  const [link, setLink] = useState('');
  const [activationByRole, setActivationByRole] = useState<Record<PendingRole, boolean> | null>(null);
  const activationAvailable = activationByRole?.[role] === true;

  useEffect(() => {
    let active = true;
    pendingAccessService.list(client.id).then(data => {
      if (active) { setItems(data.items); setAvailable(true); setActivationByRole(data.activationByRole); }
    }).catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'No se pudieron cargar los accesos.'); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [client.id]);

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setLink('');
    try {
      const access = await pendingAccessService.create(client.id, {
        role, displayName: name.trim(),
      });
      setItems(current => [...current, access]); setName('');
      notifySuccess('Acceso pendiente creado. Todavía no permite ingresar a VoxReady.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo crear el acceso.'); }
    finally { setBusy(false); }
  }

  async function generate(item: PendingAccess) {
    const convert = item.role === 'spokesperson' && !item.accountChoice;
    if (convert && !await confirmAction('El vocero podrá elegir su cuenta de Entra con el nuevo enlace. El enlace anterior quedará invalidado y el correo anterior se conservará como referencia. ¿Continuar?')) return;
    setBusy(true); setError(''); setLink('');
    try {
      const origin = invitationOrigin();
      const result = await pendingAccessService.invitation(client.id, item.id, convert);
      setLink(buildInvitationUrl(result.activationPath, origin));
      setItems(current => current.map(row => row.id === item.id ? { ...row, expiresAt: result.expiresAt,
        accountChoice: result.accountChoice, state: 'invited' } : row));
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo generar el enlace.'); }
    finally { setBusy(false); }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(link); showToast('Enlace copiado.', 'info'); }
    catch { setError('No se pudo copiar. Selecciona el enlace y cópialo manualmente.'); }
  }

  return <div className="canvas-content client-detail-page">
    <button type="button" className="client-back" disabled={busy} onClick={onBack}><ArrowLeft size={16} aria-hidden="true" /> {backLabel}</button>
    <div className="client-detail-heading"><div><p className="client-eyebrow">GESTIÓN DE CLIENTES <span>/</span> {client.name}</p><h2>Accesos de la empresa</h2><p>Administra las invitaciones y el acceso de sus usuarios.</p></div>
      <div className="client-heading-icon"><KeyRound size={24} aria-hidden="true" /></div></div>
    {busy && !available && !error ? <LoadingView title="Cargando accesos…" description="Consultando las invitaciones y sus estados para esta empresa." /> : <>
    <p className={`client-info-banner ${activationAvailable ? '' : 'is-warning'}`} role="status"><Clock3 size={18} aria-hidden="true" /><span>{activationAvailable
      ? 'Los enlaces permiten activar el acceso mediante Microsoft Entra y vencen a las 48 horas.'
      : 'La activación con Microsoft Entra está pendiente de validación. Los enlaces pueden prepararse, pero todavía no completan el registro.'}</span></p>
    {error && <p className="master-error" role="alert">{error}</p>}
    {busy && <p role="status">Procesando…</p>}
    <form className="card client-detail-card client-access-form" onSubmit={event => void create(event)}>
      <fieldset className="master-fieldset" disabled={busy || !available}>
        <legend className="sr-only">Crear acceso pendiente</legend>
        <div className="client-section-heading"><span className="client-section-icon"><UserPlus size={19} aria-hidden="true" /></span><div><h3>Crear acceso pendiente</h3><p>Agrega una persona para preparar su invitación.</p></div></div>
        <div className="client-access-fields"><label>Tipo de acceso<select className="field" value={role} onChange={event => setRole(event.target.value as PendingRole)}>
          <option value="client_admin">Administrador cliente</option><option value="spokesperson">Vocero</option>
        </select></label>
        <label>Nombre<input className="field" required maxLength={150} placeholder="Nombre de la persona" value={name} onChange={event => setName(event.target.value)} /></label></div>
        <p className="client-form-hint"><ShieldCheck size={16} aria-hidden="true" />{role === 'spokesperson' ? 'El vocero elegirá su correo al activar mediante Microsoft Entra.'
          : 'El administrador elegirá su correo al activar mediante Microsoft Entra.'}</p>
        <div className="client-form-footer"><button type="submit" className="btn pri"><UserPlus size={16} aria-hidden="true" /> Crear acceso pendiente</button></div>
      </fieldset>
    </form>
    {link && <section className="card client-detail-card client-link-card"><div className="client-section-heading"><span className="client-section-icon"><Link2 size={19} aria-hidden="true" /></span><div><h3>Enlace listo para compartir</h3><p>Disponible durante 48 horas.</p></div></div><label>Enlace de activación
      <input className="field" readOnly value={link} onFocus={event => event.currentTarget.select()} /></label>
      <button type="button" className="btn" onClick={() => void copy()}><Copy size={15} aria-hidden="true" /> Copiar enlace</button>
      <p className="client-form-hint">Guárdalo antes de cerrar esta vista. Si generas otro, este enlace quedará invalidado.</p></section>}
    <section className="card client-detail-card"><div className="client-section-heading"><span className="client-section-icon"><UsersRound size={19} aria-hidden="true" /></span><div><h3>Accesos de esta empresa</h3><p>Consulta el estado de cada invitación.</p></div><span className="client-count">{items.length} {items.length === 1 ? 'acceso' : 'accesos'}</span></div>
      {available && !items.length ? <p className="client-empty">Aún no hay accesos. Crea uno para comenzar.</p> : items.length > 0 &&
      <div className="master-table-wrap"><table className="master-table client-detail-table"><thead><tr><th>Nombre</th><th>Rol</th><th>Correo</th><th>Estado</th><th>Vence</th><th>Enlace</th></tr></thead>
        <tbody>{items.map(item => <tr key={item.id}><td><div className="client-person"><span className="client-avatar" aria-hidden="true">{item.displayName.trim().charAt(0).toLocaleUpperCase()}</span><strong>{item.displayName}</strong></div></td><td>{item.role === 'client_admin' ? 'Administrador cliente' : 'Vocero'}</td>
          <td>{item.accountChoice ? <>Se elige al activar{item.email && <small> · Correo anterior conservado como referencia</small>}</>
            : item.email || 'Se elige al activar'}</td><td><span className={`access-state ${item.state}`}>{states[item.state]}</span></td>
          <td>{item.state !== 'activated' && item.expiresAt ? new Date(item.expiresAt).toLocaleString() : '—'}</td>
          <td>{item.state !== 'activated' && <button type="button" className="client-inline-action" disabled={busy} onClick={() => void generate(item)}><Link2 size={15} aria-hidden="true" />
            {item.role === 'spokesperson' && !item.accountChoice ? 'Generar enlace con cuenta a elección'
              : item.expiresAt ? 'Reemplazar enlace' : 'Generar enlace'}</button>}</td></tr>)}</tbody></table></div>}
    </section>
    </>}
  </div>;
}
