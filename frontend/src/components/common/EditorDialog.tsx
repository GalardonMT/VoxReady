'use client';

import React, { useEffect, useRef } from 'react';
import styles from './EditorDialog.module.css';

export function EditorDialog({ titleId, busy, onClose, returnFocus, children }: {
  titleId: string;
  busy: boolean;
  onClose: () => void;
  returnFocus?: HTMLElement | null;
  children: React.ReactNode;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const focusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    focusRef.current = returnFocus ?? document.activeElement as HTMLElement | null;
    const htmlOverflow = document.documentElement.style.overflow;
    const bodyOverflow = document.body.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    document.body.style.overflow = 'hidden';
    dialog?.showModal();
    return () => {
      dialog?.close();
      document.documentElement.style.overflow = htmlOverflow;
      document.body.style.overflow = bodyOverflow;
      focusRef.current?.focus();
    };
  }, []);

  return <dialog ref={dialogRef} className={styles.dialog} aria-labelledby={titleId} aria-busy={busy}
    onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}>
    {children}
  </dialog>;
}
