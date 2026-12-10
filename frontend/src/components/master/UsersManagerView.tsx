'use client';

import { useEffect, useState } from 'react';
import { Building2, ShieldCheck, UsersRound } from 'lucide-react';
import type { ClientInfo } from '../../types/api';
import { clientService } from '../../services/clientService';
import { ClientManagerView } from './ClientManagerView';
import { ClientSpokespersonsView } from './ClientSpokespersonsView';
import { PendingAccessView } from './PendingAccessView';
import { MasterUsersView } from './MasterUsersView';
import { AllUsersView } from './AllUsersView';
import styles from './UsersManagerView.module.css';
import { LoadingView } from '../common/LoadingView';

type Section = 'all' | 'clients' | 'spokespersons' | 'masters';

function SpokespersonManagement() {
  const [clients, setClients] = useState<ClientInfo[]>([]);
  const [clientId, setClientId] = useState('');
  const [loading, setLoading] = useState(true);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [error, setError] = useState('');
  const [screen, setScreen] = useState<'select' | 'view' | 'invite'>('select');
  const [attempt, setAttempt] = useState(0);
  const client = clients.find(item => item.id === clientId);

  useEffect(() => {
    let active = true;
    clientService.list().then(items => { if (active) { setClients(items); setError(''); } })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'No se pudieron cargar las empresas.'); })
      .finally(() => { if (active) { setLoading(false); setHasLoaded(true); } });
    return () => { active = false; };
  }, [attempt]);

  if (client?.hasActiveAdmin && screen === 'view') return <ClientSpokespersonsView client={client} onBack={() => setScreen('select')} />;
  if (client && screen === 'invite') return <PendingAccessView client={client} initialRole="spokesperson" backLabel="Volver a voceros" onBack={() => {
    setScreen('select'); setLoading(true); setAttempt(value => value + 1);
  }} />;

  if (loading && !hasLoaded) return <LoadingView title="Cargando usuarios voceros…" description="Buscando las empresas y sus accesos." />;

  return <div className="canvas-content">
    <div className="master-heading"><div><h2>Voceros</h2><p className="legend">Consulta los voceros e invita personas a una empresa.</p></div>
      <button type="button" className="btn ghost" disabled={loading} onClick={() => { setLoading(true); setAttempt(value => value + 1); }}>Actualizar</button></div>
    {loading && <LoadingView title="Actualizando empresas…" description="Consultando las empresas y sus accesos." />}
    {error && <p role="alert" className="master-error">{error}</p>}
    <section className={`card ${styles.form}`}>
      <label>Empresa<select className="field" value={clientId} disabled={loading || !!error} onChange={event => setClientId(event.target.value)}>
        <option value="">Selecciona una empresa</option>{clients.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
      </select></label>
      {!loading && !error && !clients.length && <p>No hay empresas. Crea una desde Clientes para comenzar.</p>}
      {client && client.hasActiveAdmin !== true && <p className="legend" role="status">Puedes invitar voceros o administradores cliente desde Invitar vocero. Para consultar los voceros, el administrador cliente debe activar su acceso.</p>}
      <div className="master-actions">
        <button type="button" className="btn" disabled={loading || !!error || client?.hasActiveAdmin !== true} onClick={() => setScreen('view')}>Ver voceros</button>
        <button type="button" className="btn pri" disabled={loading || !!error || !client} onClick={() => setScreen('invite')}>Invitar vocero</button>
      </div>
    </section>
  </div>;
}

export function UsersManagerView() {
  const [section, setSection] = useState<Section>('all');
  const [clientSearch, setClientSearch] = useState('');
  return <div className="canvas-content">
    <div className="master-heading"><div><h1>Usuarios</h1><p className="legend">Gestiona clientes, voceros y configuradores maestros.</p></div></div>
    <nav className={styles.tabs} aria-label="Tipos de usuarios">
      <button type="button" className={`btn ${section === 'all' ? 'pri' : 'ghost'}`} aria-pressed={section === 'all'} onClick={() => setSection('all')}><UsersRound size={18} aria-hidden="true" />Todos los usuarios</button>
      <button type="button" className={`btn ${section === 'clients' ? 'pri' : 'ghost'}`} aria-pressed={section === 'clients'} onClick={() => { setClientSearch(''); setSection('clients'); }}><Building2 size={18} aria-hidden="true" />Clientes</button>
      <button type="button" className={`btn ${section === 'spokespersons' ? 'pri' : 'ghost'}`} aria-pressed={section === 'spokespersons'} onClick={() => setSection('spokespersons')}><UsersRound size={18} aria-hidden="true" />Voceros</button>
      <button type="button" className={`btn ${section === 'masters' ? 'pri' : 'ghost'}`} aria-pressed={section === 'masters'} onClick={() => setSection('masters')}><ShieldCheck size={18} aria-hidden="true" />Maestros</button>
    </nav>
    <div className={styles.content}>
      {section === 'all' && <AllUsersView onManage={person => { setClientSearch(person.clientName || ''); setSection('clients'); }} />}
      {section === 'clients' && <ClientManagerView key={clientSearch} initialSearch={clientSearch} />}
      {section === 'spokespersons' && <SpokespersonManagement />}
      {section === 'masters' && <MasterUsersView />}
    </div>
  </div>;
}
