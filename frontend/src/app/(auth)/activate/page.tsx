'use client';

import { useConfirm } from '../../../context/ConfirmContext';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import { ArrowLeft, ArrowRight, Check, CircleAlert, Clock3, LoaderCircle, ShieldCheck, UserRound } from 'lucide-react';
import { useMsal } from '@azure/msal-react';
import { InteractionStatus } from '@azure/msal-browser';
import { isAzureConfigured, loginRedirectRequest, loginRequest, registrationRedirectRequest } from '../../../services/authConfig';
import { useAuth } from '../../../context/AuthContext';
import { accessDiagnosticStep } from '../../../services/accessDiagnosticStep';
import { inspectInvitation, checkInvitationIdentity, completeInvitation,
  type InvitationInspection, type IdentityStatus } from '../../../services/pendingAccessService';
import styles from './activation.module.css';

function MicrosoftMark() {
  return <svg width="20" height="20" viewBox="0 0 23 23" aria-hidden="true">
    <path fill="#f35325" d="M1 1h10v10H1z" /><path fill="#81bc06" d="M12 1h10v10H12z" />
    <path fill="#05a6f0" d="M1 12h10v10H1z" /><path fill="#ffba08" d="M12 12h10v10H12z" />
  </svg>;
}

function EntraActivation() {
  const confirmAction = useConfirm();
  const { instance, accounts, inProgress } = useMsal();
  const { refreshProfile } = useAuth();
  const [invitation, setInvitation] = useState<InvitationInspection | null>(null);
  const [status, setStatus] = useState<IdentityStatus | null>(null);
  const [message, setMessage] = useState('Comprobando enlace…');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [completed, setCompleted] = useState(false);
  const account = instance.getActiveAccount() || accounts[0];
  const canActivate = account && invitation?.activationAvailable && (
    invitation.role === 'client_admin' || invitation.accountChoice || status?.fixedEmailActivationAvailable === true);

  useEffect(() => {
    let active = true;
    inspectInvitation(window.location.hash.slice(1)).then(data => {
      if (active) {
        setInvitation(data);
        setMessage(data.role === 'spokesperson' && !data.accountChoice
          ? 'Crea tu cuenta con el correo que registró el configurador maestro para este vocero. Si ya tienes una cuenta, puedes usarla.'
          : 'Crea tu cuenta en Microsoft para registrarte en VoxReady. Si ya tienes una cuenta, puedes usarla.');
      }
    }).catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'No se pudo comprobar el enlace.'); });
    return () => { active = false; };
  }, []);

  async function authenticate(mode: 'register' | 'login') {
    setError(''); setStatus(null);
    try {
      // MSAL conserva el retorno y valida state/nonce/PKCE. No se envía el secreto
      // al endpoint Entra; permanece en el fragmento del retorno del mismo sitio.
      const request = mode === 'register' ? registrationRedirectRequest : loginRedirectRequest;
      await instance.loginRedirect({ ...request, redirectStartPage: window.location.href });
    } catch { setError('No se pudo abrir Microsoft Entra. Inténtalo nuevamente.'); }
  }

  async function bearer() {
    if (!account) throw new Error('Inicia sesión primero.');
    return (await accessDiagnosticStep(
      () => instance.acquireTokenSilent({ ...loginRequest, account, forceRefresh: true }), 20000,
      'Microsoft Entra no respondió en 20 segundos. Vuelve a seleccionar tu cuenta e inténtalo nuevamente.')).accessToken;
  }

  async function check() {
    setBusy(true); setError(''); setStatus(null);
    try { setStatus(await checkInvitationIdentity(await bearer())); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo comprobar la identidad.'); }
    finally { setBusy(false); }
  }

  async function activate() {
    if (invitation?.role === 'master_config' && !await confirmAction('Activarás un acceso de configurador maestro con administración sobre todas las empresas y permiso para crear otros maestros. ¿Vincular este acceso a la cuenta seleccionada?')) return;
    setBusy(true); setError('');
    try {
      const accessToken = await bearer();
      if (invitation?.role === 'master_config') await completeInvitation(window.location.hash.slice(1), accessToken, true);
      else await completeInvitation(window.location.hash.slice(1), accessToken);
      window.history.replaceState(null, '', window.location.pathname);
      setCompleted(true); setInvitation(null); setStatus(null);
      setMessage('Acceso activado. El enlace ya fue utilizado y no puede volver a activar otra cuenta.');
      await refreshProfile();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo confirmar la activación. Consulta su estado antes de intentarlo nuevamente.'); }
    finally { setBusy(false); }
  }

  const disabled = busy || inProgress !== InteractionStatus.None;

  return <div className={styles.flow}>
    {invitation && <div className={styles.invitationMeta}>
      <span className={styles.role}><UserRound size={14} aria-hidden="true" />
        {invitation.role === 'master_config' ? 'Acceso de configurador maestro' : invitation.role === 'client_admin' ? 'Acceso de cliente' : 'Acceso de vocero'}</span>
      <span className={styles.expiry}><Clock3 size={14} aria-hidden="true" /> Vigencia: 48 horas</span>
    </div>}
    <div className={styles.heading}>
      <span className={`${styles.headingIcon} ${completed ? styles.completeIcon : ''}`}>
        {completed ? <Check size={25} aria-hidden="true" /> : <ShieldCheck size={25} aria-hidden="true" />}
      </span>
      <p className={styles.eyebrow}>{completed ? 'Todo listo' : 'Bienvenido a VoxReady'}</p>
      <h1 id="activation-title">{completed ? 'Tu acceso está activado' : 'Activa tu acceso'}</h1>
      <p className={styles.description} role="status">
        {!invitation && !completed && !error && <LoaderCircle className={styles.spinner} size={16} aria-hidden="true" />}
        {error && !invitation && !completed ? 'No pudimos validar tu invitación.' : message}
      </p>
    </div>
    {error && <div className={styles.error} role="alert"><CircleAlert size={19} aria-hidden="true" /><p>{error}</p></div>}
    {busy && <p className={styles.progress} role="status" aria-live="polite"><LoaderCircle className={styles.spinner} size={16} aria-hidden="true" /> Comprobando la cuenta y el acceso. Espera el resultado…</p>}
    {invitation && <>
      {invitation.role === 'master_config' && <div className={styles.notice}><CircleAlert size={18} aria-hidden="true" /><p>Este acceso permite administrar todas las empresas, usuarios y contenidos de VoxReady, y crear otros maestros. Actívalo únicamente si estás autorizado.</p></div>}
      {!invitation.activationAvailable && <div className={styles.notice}><Clock3 size={18} aria-hidden="true" /><p>La activación está pendiente de verificación por el responsable de VoxReady. Puedes comprobar tu cuenta sin activar el acceso.</p></div>}
      {account && <div className={styles.account}><UserRound size={20} aria-hidden="true" /><div><span>Cuenta seleccionada</span><strong>{account.username || 'Microsoft Entra'}</strong></div></div>}
      <div className={styles.actions}>
        <button type="button" className={account ? styles.secondaryButton : styles.primaryButton} disabled={disabled} onClick={() => void authenticate('register')}>
          <MicrosoftMark /><span>Crear mi cuenta en Microsoft</span>
          {!account && <ArrowRight size={18} aria-hidden="true" />}
        </button>
        {!account && <p className={styles.actionHint}>Primero crearás tu cuenta en Microsoft. Después volverás aquí para confirmar tu acceso a VoxReady.</p>}
        <button type="button" className={styles.secondaryButton} disabled={disabled} onClick={() => void authenticate('login')}>
          {account ? 'Cambiar cuenta de Microsoft' : 'Ya tengo una cuenta de Microsoft'}
        </button>
        {account && <button type="button" className={styles.secondaryButton} disabled={disabled} onClick={() => void check()}><ShieldCheck size={18} aria-hidden="true" /> Comprobar cuenta</button>}
        {canActivate && <button type="button" className={styles.primaryButton} disabled={disabled} onClick={() => void activate()}>Activar acceso <ArrowRight size={18} aria-hidden="true" /></button>}
      </div>
      {status && <div className={styles.result} role="status">
        <p>Identidad y permiso de API comprobados. {(invitation.role === 'master_config' ? status.masterConfigActivationAvailable : invitation.role === 'client_admin'
          ? status.clientAdminActivationAvailable : invitation.accountChoice ? status.spokespersonActivationAvailable : status.fixedEmailActivationAvailable)
          ? 'Puedes completar la activación.' : 'Falta una condición para este tipo de acceso. No se ha activado ni consumido el enlace.'}</p>
        <details className={styles.details}><summary>Detalles de la comprobación</summary><pre>{JSON.stringify(status, null, 2)}</pre></details>
      </div>}
      <div className={styles.safetyNote}>
        <ShieldCheck size={18} aria-hidden="true" />
        <div><strong>Tú confirmas la activación</strong><p>Abrir o comprobar este enlace no lo consume.</p>
          {invitation.role === 'master_config' ? <p>Al activar, la cuenta seleccionada recibirá acceso maestro global, sin empresa asignada. No se cambiará el rol de un perfil existente.</p>
            : (invitation.role === 'client_admin' || invitation.accountChoice) && <p>Al activar, la cuenta seleccionada quedará vinculada al rol y la empresa de esta invitación. No se reasignará ningún perfil existente por correo.</p>}
        </div>
      </div>
    </>}
    <Link className={completed ? styles.primaryButton : styles.backLink} href="/login">
      {!completed && <ArrowLeft size={16} aria-hidden="true" />}{completed ? 'Ingresar a VoxReady' : 'Volver al inicio de sesión'}
      {completed && <ArrowRight size={18} aria-hidden="true" />}
    </Link>
  </div>;
}

export default function ActivatePage() {
  return <main className={styles.page}>
    <div className={styles.shell}>
      <aside className={styles.welcome} aria-label="Bienvenida a VoxReady">
        <Image className={styles.logo} src="/VoxReady_logo.png" alt="VoxReady" width={120} height={89} />
        <div className={styles.welcomeContent}>
          <span className={styles.welcomeEyebrow}>Entrenamiento en vocería</span>
          <h2>Tu voz, preparada para cada <span>desafío.</span></h2>
          <p>Tu espacio para entrenar, ganar confianza y comunicar con impacto.</p>
        </div>
        <ol className={styles.steps} aria-label="Pasos para activar tu acceso">
          <li><span>01</span><div><strong>Crea tu cuenta en Microsoft</strong><p>Si ya tienes una cuenta, puedes usarla.</p></div></li>
          <li><span>02</span><div><strong>Confirma tu acceso</strong><p>Vincula tu cuenta a la invitación.</p></div></li>
          <li><span>03</span><div><strong>Comienza en VoxReady</strong><p>Todo listo para dar el siguiente paso.</p></div></li>
        </ol>
        <div className={styles.welcomeFooter}><ShieldCheck size={16} aria-hidden="true" /> Acceso con Microsoft Entra</div>
      </aside>
      <section className={styles.card} aria-labelledby="activation-title">
        {isAzureConfigured ? <EntraActivation /> : <div className={styles.flow}>
          <div className={styles.heading}><span className={styles.headingIcon}><ShieldCheck size={25} aria-hidden="true" /></span><h1 id="activation-title">Activa tu acceso</h1></div>
          <p className={styles.error} role="alert">Microsoft Entra no está configurado. Contacta al responsable de VoxReady.</p>
          <Link className={styles.backLink} href="/login"><ArrowLeft size={16} aria-hidden="true" /> Volver al inicio de sesión</Link>
        </div>}
      </section>
    </div>
    <p className={styles.footer}>VoxReady · Preparación que se transforma en confianza.</p>
  </main>;
}
