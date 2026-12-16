'use client';

import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { ShieldCheck, X } from 'lucide-react';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  requireReason?: boolean;
  defaultReason?: string;
  tone?: 'navy' | 'red';
  loading?: boolean;
  onCancel: () => void;
  onConfirm: (reason: string) => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = 'Confirm Action',
  requireReason = false,
  defaultReason = '',
  tone = 'navy',
  loading = false,
  onCancel,
  onConfirm,
}: ConfirmDialogProps) {
  const [reason, setReason] = useState(defaultReason);

  useEffect(() => {
    setReason(defaultReason);
  }, [defaultReason, open]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !loading) onCancel();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, loading, onCancel]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-labelledby="cc-confirm-title"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-deep-navy/40 p-4"
        >
          <motion.div
            initial={{ scale: 0.96, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0.96, opacity: 0 }}
            className="w-full max-w-md rounded-2xl bg-white border border-powder-blue p-6 shadow-xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="h-9 w-9 rounded-xl bg-light-powder text-deep-navy flex items-center justify-center">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <h3 id="cc-confirm-title" className="text-base font-bold text-deep-navy">
                  {title}
                </h3>
              </div>
              <button
                type="button"
                onClick={onCancel}
                aria-label="Close confirmation dialog"
                className="rounded-lg p-1 text-charcoal/60 hover:bg-light-powder hover:text-deep-navy"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <p className="mt-3 text-sm text-charcoal/85 leading-relaxed">{description}</p>

            {requireReason && (
              <div className="mt-4">
                <label htmlFor="cc-confirm-reason" className="cc-label">
                  Audit Reason / Clinical Note
                </label>
                <textarea
                  id="cc-confirm-reason"
                  rows={3}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Enter reason for audit log..."
                  className="cc-input"
                />
              </div>
            )}

            <div className="mt-5 flex justify-end gap-2.5">
              <button type="button" onClick={onCancel} disabled={loading} className="cc-btn-secondary">
                Cancel
              </button>
              <button
                type="button"
                onClick={() => onConfirm(reason.trim() || 'Authorized operator review')}
                disabled={loading || (requireReason && !reason.trim())}
                className={tone === 'red' ? 'cc-btn-danger' : 'cc-btn-primary'}
              >
                {loading ? 'Processing...' : confirmLabel}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
