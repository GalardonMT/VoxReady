'use client';

import { useEffect, useState, type ReactNode } from 'react';
import type { Role } from '../../types/api';
import { userDirectoryService, userRoleLabels, type DirectoryScope, type DirectoryUser, type UserDirectoryPage, type UserOrder } from '../../services/userDirectoryService';
import { Pagination } from './Pagination';
import { LoadingView } from './LoadingView';
import styles from './UserDirectory.module.css';

export function UserDirectory({ scope, itemLabel, refreshKey = 0, actions }: {
  scope: DirectoryScope;
  itemLabel: string;
  refreshKey?: number;
  actions: (person: DirectoryUser) => ReactNode;
}) {
  const [query, setQuery] = useState('');
  const [role, setRole] = useState<Role | ''>('');
  const [order, setOrder] = useState<UserOrder>('name_asc');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<UserDirectoryPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setLoading(true); setError('');
      userDirectoryService.list(scope, { query, role, order, page }, controller.signal)
        .then(result => { if (!controller.signal.aborted) setData(result); })
        .catch(cause => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'No se pudo cargar la lista.'); })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [scope, query, role, order, page, attempt, refreshKey]);

  const refresh = () => { setLoading(true); setAttempt(value => value + 1); };
  const resetPage = () => { setLoading(true); setPage(1); };

  if (loading && !data) return <LoadingView
    title={`Cargando ${itemLabel}…`}
    description="Consultando las cuentas y sus estados."
  />;

  return <section className={styles.directory} aria-label={scope === 'master' ? 'Todos los usuarios' : 'Voceros de mi empresa'}>
    <div className="master-heading"><div>
      <h2>{scope === 'master' ? 'Todos los usuarios' : 'Voceros'}</h2>
      <p className="legend">{scope === 'master' ? 'Cuentas activadas de todas las empresas.' : 'Consulta el estado y los reportes de los voceros de tu empresa.'}</p>
    </div><button type="button" className="btn ghost" onClick={refresh} disabled={loading}>Actualizar</button></div>
    <div className={`card ${styles.filters}`}>
      <label>Buscar por nombre o correo
        <input type="search" className="field" placeholder="Nombre o correo" maxLength={255} value={query}
          onChange={event => { resetPage(); setQuery(event.target.value); }} />
      </label>
      {scope === 'master' && <label>Tipo de usuario
        <select className="field" value={role} onChange={event => { resetPage(); setRole(event.target.value as Role | ''); }}>
          <option value="">Todos los roles</option>
          <option value="spokesperson">Vocero</option><option value="client_admin">Administrador cliente</option><option value="master_config">Configurador maestro</option>
        </select>
      </label>}
      <label>Ordenar por
        <select className="field" value={order} onChange={event => { resetPage(); setOrder(event.target.value as UserOrder); }}>
          <option value="name_asc">Nombre: A–Z</option><option value="name_desc">Nombre: Z–A</option>
          <option value="created_desc">Creación: más recientes</option><option value="created_asc">Creación: más antiguos</option>
        </select>
      </label>
      {(query || role || order !== 'name_asc') && <button type="button" className="btn ghost" onClick={() => {
        resetPage(); setQuery(''); setRole(''); setOrder('name_asc');
      }}>Limpiar filtros</button>}
    </div>
    <div className={`card ${styles.results}`} aria-busy={loading}>
      {loading ? <LoadingView title={`Actualizando ${itemLabel}…`} description="Consultando las cuentas y sus estados." />
        : error ? <div className={styles.message} role="alert"><p className="master-error">{error}</p><button type="button" className="btn" onClick={refresh}>Reintentar</button></div>
          : !data?.items.length ? <p className={styles.message} role="status">{query || role ? 'No hay coincidencias para estos filtros.' : 'No hay cuentas activadas para mostrar.'}</p>
            : <>
              <div className={styles.tableWrap}><table className="master-table">
                <thead><tr><th scope="col">Nombre</th><th scope="col">Empresa</th><th scope="col">Estado</th><th scope="col">Rol</th><th scope="col">Acciones</th></tr></thead>
                <tbody>{data.items.map(person => <tr key={person.id}>
                  <td><strong>{person.displayName || person.email}</strong></td>
                  <td>{person.clientName || 'Sin empresa'}</td>
                  <td><span className={`pill ${person.status === 'active' ? 'on' : 'off'}`}>{person.status === 'active' ? 'Activo' : 'Suspendido'}</span>
                    {person.companyStatus === 'suspended' && <small className={styles.hint}>Empresa suspendida o no disponible</small>}
                  </td>
                  <td>{userRoleLabels[person.role]}</td>
                  <td><div className={styles.actions}>{actions(person)}</div></td>
                </tr>)}</tbody>
              </table></div>
              <Pagination page={data.page} totalPages={data.totalPages} totalItems={data.total} itemLabel={itemLabel}
                onPageChange={next => { if (next !== data.page) { setLoading(true); setPage(next); } }} />
            </>}
    </div>
  </section>;
}
