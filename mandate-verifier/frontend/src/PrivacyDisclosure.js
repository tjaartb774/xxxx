import React, { useState } from 'react';

/**
 * PrivacyDisclosure — POPIA section 18 disclosure shown to the data subject
 * BEFORE any personal data is captured.
 *
 * The text shown is configured by the merchant (Responsible Party) per flow
 * via the admin UI, and falls back to a generic message if not configured.
 *
 * Returns a record on acknowledgement:
 *   { acknowledged: true, text: <exact text shown>, ack_at: ISO string }
 *
 * Props:
 *   text: the merchant-configured disclosure text (long-form)
 *   merchantName: name shown in the heading and intro
 *   onAcknowledged(record): called on tickbox + Continue
 *   onCancel: called if user declines
 */
export default function PrivacyDisclosure({ text, merchantName = 'the merchant', onAcknowledged, onCancel }) {
  const [acknowledged, setAcknowledged] = useState(false);

  const fallback = (
    `${merchantName} is collecting your personal information to set up the debit-order ` +
    `mandate you are about to authorise. The information will be processed and retained ` +
    `in line with the Protection of Personal Information Act (POPIA), and you have the ` +
    `rights of access, correction, deletion and objection set out in that Act.\n\n` +
    `R-Tech (Pty) Ltd acts as ${merchantName}'s operator for this capture and does not ` +
    `retain your personal information beyond the capture session.`
  );

  const displayedText = (text && text.trim().length > 0) ? text : fallback;

  const handleConfirm = () => {
    if (!acknowledged) return;
    onAcknowledged({
      acknowledged: true,
      text: displayedText,
      ack_at: new Date().toISOString(),
    });
  };

  return (
    <div style={card}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
        <span style={{ fontSize: 22 }}>ℹ️</span>
        <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0 }}>How we use your personal information</h2>
      </div>
      <p style={{ fontSize: 13, color: '#6B7280', marginBottom: 14, lineHeight: 1.6 }}>
        Before we capture your details, please read this short notice from {merchantName}. This is required by South African privacy law (POPIA).
      </p>

      <div style={{
        background: '#F8F9FB',
        border: '1px solid #E5E7EB',
        borderRadius: 8,
        padding: '14px 16px',
        marginBottom: 16,
        fontSize: 13,
        lineHeight: 1.6,
        color: '#374151',
        whiteSpace: 'pre-wrap',
        maxHeight: 320,
        overflowY: 'auto',
      }}>
        {displayedText}
      </div>

      <label style={{ display: 'flex', alignItems: 'flex-start', gap: 10, cursor: 'pointer', fontSize: 13, lineHeight: 1.5, marginBottom: 18 }}>
        <input
          type="checkbox"
          checked={acknowledged}
          onChange={e => setAcknowledged(e.target.checked)}
          style={{ marginTop: 3, flexShrink: 0 }}
        />
        <span>I have read and understood this privacy notice.</span>
      </label>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button
          onClick={handleConfirm}
          disabled={!acknowledged}
          style={{
            background: acknowledged ? '#111827' : '#D1D5DB',
            color: '#fff', border: 'none', borderRadius: 9,
            padding: '11px 22px', fontWeight: 600, fontSize: 14,
            cursor: acknowledged ? 'pointer' : 'not-allowed',
          }}
        >
          Continue
        </button>
        <button onClick={onCancel} style={{
          background: '#fff', color: '#6B7280',
          border: '1px solid #E5E7EB', borderRadius: 9,
          padding: '11px 22px', fontWeight: 500, fontSize: 14, cursor: 'pointer',
        }}>
          I do not wish to continue
        </button>
      </div>

      <p style={{ fontSize: 11, color: '#9CA3AF', marginTop: 14, lineHeight: 1.5 }}>
        Your acknowledgement and the exact text shown above are recorded in a tamper-evident audit log with a timestamp.
      </p>
    </div>
  );
}

const card = {
  background: '#fff',
  borderRadius: 16,
  border: '1px solid #E5E7EB',
  padding: '24px 28px',
  maxWidth: 640,
  margin: '0 auto',
};
