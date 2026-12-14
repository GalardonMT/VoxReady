'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import styles from './ConfirmContext.module.css';

type Request = { message: string; resolve: (confirmed: boolean) => void };
const ConfirmContext = createContext<((message: string) => Promise<boolean>) | null>(null);

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [request, setRequest] = useState<Request | null>(null);
  const pending = useRef<Request | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const confirm = useCallback((message: string) => {
    if (pending.current) return Promise.resolve(false);
    return new Promise<boolean>(resolve => {
      const next = { message, resolve };
      pending.current = next;
      setRequest(next);
    });
  }, []);
  const settle = useCallback((confirmed: boolean) => {
    const current = pending.current;
    pending.current = null;
    setRequest(null);
    current?.resolve(confirmed);
  }, []);

  useEffect(() => {
    if (!request) return;
    const dialog = dialogRef.current;
    const root = document.documentElement;
    const body = document.body;
    const rootOverflow = root.style.overflow;
    const bodyOverflow = body.style.overflow;
    root.style.overflow = 'hidden';
    body.style.overflow = 'hidden';
    dialog?.showModal();
    cancelRef.current?.focus();
    return () => {
      dialog?.close();
      root.style.overflow = rootOverflow;
      body.style.overflow = bodyOverflow;
    };
  }, [request]);

  useEffect(() => () => {
    pending.current?.resolve(false);
    pending.current = null;
  }, []);

  return <ConfirmContext.Provider value={confirm}>
    {children}
    {request && <dialog ref={dialogRef} className={styles.dialog} aria-labelledby="action-confirm-title" aria-describedby="action-confirm-message"
      onCancel={event => { event.preventDefault(); settle(false); }}>
      <header className={styles.header}>
        <h2 id="action-confirm-title">Confirmar acción</h2>
        <button type="button" className={styles.close} onClick={() => settle(false)} aria-label="Cerrar confirmación">×</button>
      </header>
      <p id="action-confirm-message" className={styles.message}>{request.message}</p>
      <div className={styles.actions}>
        <button ref={cancelRef} type="button" className="btn ghost" onClick={() => settle(false)}>Cancelar</button>
        <button type="button" className="btn pri" onClick={() => settle(true)}>Confirmar</button>
      </div>
    </dialog>}
  </ConfirmContext.Provider>;
}

export function useConfirm() {
  const confirm = useContext(ConfirmContext);
  if (!confirm) throw new Error('useConfirm requires ConfirmProvider');
  return confirm;
}
