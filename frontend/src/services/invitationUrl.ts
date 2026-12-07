const defaultInvitationOrigin = 'https://vox-ready.vercel.app';

export function invitationOrigin(): string {
  const configured = process.env.NEXT_PUBLIC_INVITATION_BASE_URL?.trim() || defaultInvitationOrigin;
  try {
    const url = new URL(configured);
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
    if ((url.protocol !== 'https:' && !(url.protocol === 'http:' && local))
      || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
      throw new Error('Invalid invitation origin');
    }
    return url.origin;
  } catch {
    throw new Error('Configura NEXT_PUBLIC_INVITATION_BASE_URL con el dominio HTTPS del sitio, sin ruta ni parámetros. HTTP solo está permitido en localhost.');
  }
}

export function buildInvitationUrl(activationPath: string, origin = invitationOrigin()): string {
  if (!/^\/activate\/#[A-Za-z0-9_-]{43}$/.test(activationPath)) {
    throw new Error('La API devolvió una ruta de activación no válida.');
  }
  return new URL(activationPath, origin).href;
}
