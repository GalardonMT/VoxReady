'use client';

import { useConfirm } from '../../context/ConfirmContext';

import { useEffect, useState } from 'react';
import { CircleAlert, Copy, Link2, ShieldCheck } from 'lucide-react';
import { masterUserService, type MasterInvitation, type MasterUsers } from '../../services/masterUserService';
import { buildInvitationUrl, invitationOrigin } from '../../services/invitationUrl';
import styles from './UsersManagerView.module.css';
import { LoadingView } from '../common/LoadingView';
import { useSuccessToast, useToast } from '../../context/ToastContext';

const states = { pending: 'Sin enlace', invited: 'Enlace vigente', expired: 'Enlace vencido', activated: 'Activado' };
const globalWarning = 'El configurador maestro podrá administrar todas las empresas, usuarios, contenidos y evaluaciones de VoxReady, y crear otros maestros.';

export function MasterUsersView() {
  const confirmAction = useConfirm();
  const notifySuccess = useSuccessToast();
  const showToast = useToast();
  const [data, setData] = useState<MasterUsers | null>(null);
  const [name, setName] = useState('');
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState(true);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [error, setError] = useState('');
  const [link, setLink] = useState('');
  const [filter, setFilter] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    masterUserService.list().then(result => { if (active) { setData(result); setError(''); } })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'No se pudieron cargar los maestros.'); })
      .finally(() => { if (active) { setBusy(false); setHasLoaded(true); } });
    return () => { active = false; };
  }, [attempt]);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    if (busy || !acknowledged || !data?.creationAvailable || !name.trim()) return;
    if (!await confirmAction(`${globalWarning}\n\nSe preparará el acceso para “${name.trim()}”. La persona elegirá su cuenta al activar. ¿Crear este acceso global?`)) return;
    setBusy(true); setError(''); setLink('');
    try {
      const result = await masterUserService.create(name, acknowledged);
      setData(current => current ? { ...current, items: [...current.items, result] } : current);
      setName(''); setAcknowledged(false);
      notifySuccess('Acceso maestro pendiente creado. Genera el enlace para invitar a la persona.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo crear el acceso.'); }
    finally { setBusy(false); }
  }

  async function generate(item: MasterInvitation) {
    if (busy || !data?.creationAvailable) return;
    if (!await confirmAction(`${globalWarning}\n\nEl enlace permitirá activar una cuenta con esos permisos. ${item.expiresAt ? 'El enlace anterior quedará invalidado. ' : ''}¿Generar el enlace para “${item.displayName}”?`)) return;
    setBusy(true); setError(''); setLink('');
    try {
      const origin = invitationOrigin();
      const result = await masterUserService.invitation(item.id, true);
      setLink(buildInvitationUrl(result.activationPath, origin));
      setData(current => current ? { ...current, items: current.items.map(row => row.id === item.id
        ? { ...row, state: 'invited', expiresAt: result.expiresAt } : row) } : current);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo generar el enlace.'); }
    finally { setBusy(false); }
  }

  async function copy() {
    if (!link || !await confirmAction(`${globalWarning}\n\nComparte el enlace únicamente con la persona autorizada mediante un canal privado. Quien lo reciba podrá elegir la cuenta que activará. ¿Copiar para compartir?`)) return;
    try { await navigator.clipboard.writeText(link); showToast('Enlace copiado. Compártelo únicamente con la persona autorizada.', 'info'); }
    catch { setError('No se pudo copiar. Puedes seleccionar el enlace y copiarlo manualmente.'); }
  }

  const term = filter.trim().toLocaleLowerCase('es');
  const masters = data?.masters.filter(item => `${item.displayName} ${item.email}`.toLocaleLowerCase('es').includes(term)) ?? [];
  if (busy && !hasLoaded) return <LoadingView title="Cargando usuarios maestros…" description="Recuperando los accesos y las invitaciones." />;
  return <div className="canvas-content">
    <div className="master-heading"><div><h2>Configuradores maestros</h2><p className="legend">Acceso global, sin empresa asignada. Solo un maestro puede crear nuevos maestros.</p></div>
      <button type="button" className="btn ghost" disabled={busy} onClick={() => { setBusy(true); setAttempt(value => value + 1); }}>Actualizar</button></div>
    <p className="client-info-banner is-warning"><CircleAlert size={20} aria-hidden="true" /><span>{globalWarning}</span></p>
    {busy && <p role="status">Procesando…</p>}
    {error && <p className="master-error" role="alert">{error}</p>}
    {data && !data.creationAvailable && <p className="master-error" role="status">La creación de maestros aún no está habilitada. Contacta al administrador de la plataforma.</p>}
    <form className={`card ${styles.form}`} onSubmit={event => void create(event)}>
      <h3>Crear acceso maestro</h3>
      <fieldset className="master-fieldset" disabled={busy || !data?.creationAvailable}>
        <label htmlFor="master-display-name">Nombre de la persona<input id="master-display-name" className="field" required maxLength={150} value={name} onChange={event => setName(event.target.value)} /></label>
        <p className="legend">La persona elegirá su cuenta mediante Microsoft Entra. El acceso se habilita al completar la activación.</p>
        <label className={styles.acknowledgement}><input type="checkbox" required checked={acknowledged} onChange={event => setAcknowledged(event.target.checked)} /><span>Confirmo que esta persona está autorizada para administrar toda la plataforma y crear otros maestros.</span></label>
        <button type="submit" className="btn pri" disabled={!acknowledged || !name.trim()}><ShieldCheck size={17} aria-hidden="true" /> Crear acceso maestro</button>
      </fieldset>
    </form>
    {link && <section className={`card ${styles.section}`}><h3>Enlace de activación maestro</h3>
      <p className="legend">Concede acceso global. Vence a las 48 horas y solo puede usarse una vez. Conserva el enlace antes de salir de esta vista.</p>
      <label>Enlace<input className="field" readOnly value={link} onFocus={event => event.currentTarget.select()} /></label>
      <button type="button" className="btn" disabled={busy} onClick={() => void copy()}><Copy size={16} aria-hidden="true" /> Copiar para compartir</button>
    </section>}
    <section className={`card ${styles.section}`}><h3>Invitaciones de maestros</h3>
      {data && !data.items.length ? <p>No hay invitaciones de maestros.</p> : <div className="master-table-wrap"><table className="master-table"><thead><tr><th>Nombre</th><th>Estado</th><th>Vence</th><th>Enlace</th></tr></thead>
        <tbody>{data?.items.map(item => <tr key={item.id}><td>{item.displayName}</td><td>{states[item.state]}</td><td>{item.state !== 'activated' && item.expiresAt ? new Date(item.expiresAt).toLocaleString() : '—'}</td>
          <td>{item.state !== 'activated' && <button type="button" className="btn ghost" disabled={busy || !data.creationAvailable} onClick={() => void generate(item)}><Link2 size={15} aria-hidden="true" />{item.expiresAt ? 'Reemplazar enlace' : 'Generar enlace'}</button>}</td></tr>)}</tbody></table></div>}
    </section>
    <section className={`card ${styles.section}`}><h3>Maestros registrados</h3>
      <label>Buscar por nombre o correo<input className="field" type="search" value={filter} onChange={event => setFilter(event.target.value)} /></label>
      {data && !masters.length ? <p>No hay maestros que coincidan con la búsqueda.</p> : <div className="master-table-wrap"><table className="master-table"><thead><tr><th>Nombre</th><th>Correo</th><th>Alcance</th></tr></thead><tbody>{masters.map(item => <tr key={item.id}><td>{item.displayName}</td><td>{item.email}</td><td>Todas las empresas</td></tr>)}</tbody></table></div>}
    </section>
  </div>;
}
