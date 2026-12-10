'use client';

import Link from 'next/link';
import { UserDirectory } from '../common/UserDirectory';

export function SpokespersonListView() {
  return <div className="canvas-content">
    <UserDirectory scope="client" itemLabel="voceros" actions={person => (
      <Link href={`/admin/voceros/detalle/?id=${encodeURIComponent(person.id)}`} className="btn">Ver reportes y estadísticas →</Link>
    )} />
  </div>;
}