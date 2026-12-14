'use client';

import { useConfirm } from '../../context/ConfirmContext';

import { useState } from 'react';
import { ArrowLeft, Building2, CalendarDays, CircleAlert, Mail, ShieldCheck } from 'lucide-react';
import { UserDirectory } from '../common/UserDirectory';
import { SpokespersonDetail } from './ClientSpokespersonsView';
import { userDirectoryService, userRoleLabels, type DirectoryUser } from '../../services/userDirectoryService';
import styles from './AllUsersView.module.css';
import { useSuccessToast, useToast } from '../../context/ToastContext';

function creationDate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return { date: 'Sin fecha registrada', time: '' };
  return {
    date: date.toLocaleDateString('es-CL', { day: 'numeric', month: 'long', year: 'numeric' }),
    time: date.toLocaleTimeString('es-CL', { hour: '2-digit', minute: '2-digit', hour12: false }),
  };
}

export function AllUsersView({ onManage }: { onManage: (person: DirectoryUser) => void }) {
  const confirmAction = useConfirm();
  const notifySuccess = useSuccessToast();
  const showToast = useToast();
  const [selected, setSelected] = useState<DirectoryUser | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [busyId, setBusyId] = useState('');
  const registered = selected ? creationDate(selected.createdAt) : null;
  const initials = selected?.displayName?.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join('').toLocaleUpperCase('es') || selected?.email.charAt(0).toLocaleUpperCase('es');

  async function changeStatus(person: DirectoryUser) {
    const next = person.accountStatus === 'active' ? 'suspended' : 'active';
    const name = person.displayName || person.email;
    if (!await confirmAction(next === 'suspended'
      ? `Suspender a ${name} bloqueará su acceso incluso con una sesión iniciada. ¿Continuar?`
      : `¿Reactivar la cuenta de ${name}?${person.companyStatus === 'suspended' ? ' Su empresa seguirá suspendida y su acceso continuará bloqueado.' : ''}`)) return;
    setBusyId(person.id);
    try {
      await userDirectoryService.setStatus(person.id, next);
      if (next === 'suspended') showToast('Cuenta suspendida.', 'danger');
      else notifySuccess('Cuenta reactivada.');
      setRefreshKey(value => value + 1);
    } catch (cause) {
      showToast(cause instanceof Error ? cause.message : 'No se pudo cambiar el estado.', 'error');
    } finally { setBusyId(''); }
  }

  return <div className="canvas-content">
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
    {selected && <section className={styles.detail} aria-label="Detalle del usuario">
      <button type="button" className={styles.back} onClick={() => setSelected(null)}><ArrowLeft size={17} aria-hidden="true" />Volver a todos los usuarios</button>
      <div className={styles.profileCard}>
        <header className={styles.profileHeader}>
          <div className={styles.identity}>
            <span className={styles.avatar} aria-hidden="true">{initials}</span>
            <div className={styles.name}>
              <p className={styles.eyebrow}>Perfil de usuario</p>
              <h2>{selected.displayName || selected.email}</h2>
              <p className={styles.subtitle}>{userRoleLabels[selected.role]} · VoxReady</p>
            </div>
          </div>
          <div className={styles.accountState}>
            <span className={styles.stateLabel}>Estado de la cuenta</span>
            <span className={`${styles.status} ${selected.accountStatus === 'active' ? styles.active : styles.suspended}`}>
              <span className={styles.statusDot} aria-hidden="true" />{selected.accountStatus === 'active' ? 'Activo' : 'Suspendido'}
            </span>
          </div>
        </header>
        <dl className={styles.fields}>
          <div className={styles.field}>
            <dt><Mail size={17} aria-hidden="true" />Correo electrónico</dt><dd>{selected.email}</dd>
          </div>
          <div className={styles.field}>
            <dt><Building2 size={17} aria-hidden="true" />Empresa</dt><dd>{selected.clientName || 'Sin empresa asignada'}</dd>
          </div>
          <div className={styles.field}>
            <dt><ShieldCheck size={17} aria-hidden="true" />Rol en la plataforma</dt><dd>{userRoleLabels[selected.role]}</dd>
          </div>
          <div className={styles.field}>
            <dt><CalendarDays size={17} aria-hidden="true" />Fecha de creación</dt>
            <dd>{registered?.date}{registered?.time && <span className={styles.time}>{registered.time} h</span>}</dd>
          </div>
        </dl>
        {selected.companyStatus === 'suspended' && <div className={styles.companyNotice} role="note">
          <CircleAlert size={19} aria-hidden="true" />
          <div><strong>Empresa suspendida o no disponible</strong><p>El acceso está bloqueado mientras la empresa permanezca en este estado.</p></div>
        </div>}
      </div>
      {selected.role === 'spokesperson' && selected.clientId && <div className={styles.progress}>
        <SpokespersonDetail clientId={selected.clientId} spokesperson={selected} />
      </div>}
    </section>}
  </div>;
}
