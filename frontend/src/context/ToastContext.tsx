'use client';

import { createContext, useCallback, useContext, useMemo, useRef, useState, useEffect, type ReactNode } from 'react';
import { X } from 'lucide-react';
import styles from './ToastContext.module.css';

type ToastTone = 'success' | 'danger' | 'error' | 'warning' | 'info' | 'neutral';
type Toast = { id: number; message: string; tone: ToastTone };
type ToastContextValue = {
  showToast: (message: string, tone?: ToastTone) => void;
};

const ToastContext = createContext<ToastContextValue | null>(null);
const TOAST_DURATION_MS = 20_000;
const TOAST_FADE_MS = 250;

function ToastBubble({ toast, onClose }: { toast: Toast; onClose: (id: number) => void }) {
  const [isLeaving, setIsLeaving] = useState(false);
  const closeTimer = useRef<number | null>(null);

  useEffect(() => {
    const fadeTimer = window.setTimeout(() => setIsLeaving(true), TOAST_DURATION_MS - TOAST_FADE_MS);
    const removeTimer = window.setTimeout(() => onClose(toast.id), TOAST_DURATION_MS);
    return () => {
      window.clearTimeout(fadeTimer);
      window.clearTimeout(removeTimer);
      if (closeTimer.current) window.clearTimeout(closeTimer.current);
    };
  }, [toast.id, onClose]);

  const close = () => {
    if (isLeaving) return;
    setIsLeaving(true);
    closeTimer.current = window.setTimeout(() => onClose(toast.id), TOAST_FADE_MS);
  };

  return (
    <div className={`${styles.bubble} ${styles[toast.tone]} ${isLeaving ? styles.leaving : ''}`} role={toast.tone === 'error' ? 'alert' : 'status'}>
      <span className={styles.message}>{toast.message}</span>
      <button type="button" className={styles.close} onClick={close} aria-label={`Cerrar aviso: ${toast.message}`}>
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  );
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(0);

  const showToast = useCallback((message: string, tone: ToastTone = 'info') => {
    if (!message.trim()) return;
    const id = ++nextId.current;
    setToasts(current => [{ id, message, tone }, ...current]);
  }, []);

  const dismiss = useCallback((id: number) => {
    setToasts(current => current.filter(toast => toast.id !== id));
  }, []);
  const value = useMemo(() => ({ showToast }), [showToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className={styles.stack} aria-label="Avisos recientes">
        {toasts.map(toast => <ToastBubble key={toast.id} toast={toast} onClose={dismiss} />)}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) throw new Error('useToast must be used within a ToastProvider');
  return context.showToast;
}

export function useSuccessToast() {
  const showToast = useToast();
  return useCallback((message: string) => showToast(message, 'success'), [showToast]);
}

export function useDangerToast() {
  const showToast = useToast();
  return useCallback((message: string) => showToast(message, 'danger'), [showToast]);
}
