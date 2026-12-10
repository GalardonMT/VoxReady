'use client';

import { useState } from 'react';
import { UserDirectory } from '../common/UserDirectory';
import { SpokespersonDetail } from './ClientSpokespersonsView';
import { userDirectoryService, userRoleLabels, type DirectoryUser } from '../../services/userDirectoryService';

export function AllUsersView({ onManage }: { onManage: (person: DirectoryUser) => void }) {
  const [selected, setSelected] = useState<DirectoryUser | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [busyId, setBusyId] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  async function changeStatus(person: DirectoryUser) {
    const next = person.accountStatus === 'active' ? 'suspended' : 'active';
    const name = person.displayName || person.email;
    if (!window.confirm(next === 'suspended'
      ? `Suspender a ${name} bloqueará su acceso incluso con una sesión iniciada. ¿Continuar?`
      : `¿Reactivar la cuenta de ${name}?${person.companyStatus === 'suspended' ? ' Su empresa seguirá suspendida y su acceso continuará bloqueado.' : ''}`)) return;
    setBusyId(person.id); setError(''); setNotice('');
    try {
      await userDirectoryService.setStatus(person.id, next);
      setNotice(next === 'suspended' ? 'Cuenta suspendida.' : 'Cuenta reactivada.');
      setRefreshKey(value => value + 1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'No se pudo cambiar el estado.');
    } finally { setBusyId(''); }
  }

  return <div className="canvas-content">
    {notice && <p className="master-success" role="status">{notice}</p>}
    {error && <p className="master-error" role="alert">{error}</p>}
    <div hidden={!!selected}>
      <UserDirectory scope="master" itemLabel="usuarios" refreshKey={refreshKey} actions={person => <>
        <button type="button" className="btn" onClick={() => setSelected(person)}>Ver detalles</button>
        {person.role !== 'master_config' && <>
          <button type="button" className="btn" onClick={() => onManage(person)}>Gestionar {person.clientId ? 'empresa' : 'vocero'}</button>
          <button type="button" className="btn ghost" disabled={!!busyId} onClick={() => void changeStatus(person)}>
            {busyId === person.id ? 'Guardando…' : person.accountStatus === 'suspended' ? 'Reactivar cuenta' : 'Suspender cuenta'}
          </button>
        </>}
      </>} />
    </div>
    {selected && <section aria-label="Detalle del usuario">
      <button type="button" className="btn ghost" onClick={() => setSelected(null)}>← Volver a todos los usuarios</button>
      <div className="card" style={{ margin: '18px 0' }}>
        <h2>{selected.displayName || selected.email}</h2>
        <dl>
          <dt>Correo</dt><dd>{selected.email}</dd>
          <dt>Empresa</dt><dd>{selected.clientName || 'Sin empresa'}</dd>
          <dt>Rol</dt><dd>{userRoleLabels[selected.role]}</dd>
          <dt>Estado de la cuenta</dt><dd>{selected.accountStatus === 'active' ? 'Activo' : 'Suspendido'}</dd>
          {selected.companyStatus === 'suspended' && <><dt>Empresa</dt><dd>Suspendida o no disponible</dd></>}
          <dt>Fecha de creación</dt><dd>{new Date(selected.createdAt).toLocaleString('es-CL')}</dd>
        </dl>
      </div>
      {selected.role === 'spokesperson' && selected.clientId && <SpokespersonDetail clientId={selected.clientId} spokesperson={selected} />}
    </section>}
  </div>;
}
