import React, { useState } from 'react';

/**
 * MandateAuthorisation — the actual legal consent to a debit-order mandate.
 *
 * This is the operative consent — what the user is signing. The text is configured
 * by the merchant (Responsible Party) per flow and should reflect PASA-mandated
 * declaration wording.
 *
 * Note: this component shows the declaration and captures the user's intent to
 * sign. The actual signing artifact (drawn signature, OTP, voice) is captured
 * separately by the signing component that follows, and chained into the
 * audit record alongside this declaration acknowledgement.
 *
 * Props:
 *   text: the merchant-configured declaration text
 *   mandateSummary: structured summary of what the user is authorising
 *                   (amount, frequency, beneficiary) — shown above the declaration
 *   merchantName: shown in the heading
 *   onAcknowledged(record): called on tickbox + Continue
 *   onCancel: called if user declines
 */
export default function MandateAuthorisation({
  text, mandateSummary, merchantName = 'the merchant',
  onAcknowledged, onCancel,
}) {
  const [acknowledged, setAcknowledged] = useState(false);

  const fallback = (
    `I authorise ${merchantName} to draw the amount stated above from my bank account ` +
    `on the dates and frequency stated. I understand this authorisation is not transferable, ` +
    `that I may cancel it in writing, and that I have the right to dispute any payment made ` +
    `under it within the dispute window prescribed by the Payments Association of South Africa.`
  );
  const displayedText = (text && text.trim().length > 0) ? text : fallback;

  const handleConfirm = () => {
    if (!acknowledged) return;
    onAcknowledged({
      acknowledged: true,
      text: displayedText,
      mandate_summary: mandateSummary,
      ack_at: new Date().toISOString(),
    });
  };

  return (
    <div style={card}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
        <span style={{ fontSize: 22 }}>✍️</span>
        <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0 }}>Mandate authorisation</h2>
      </div>
      <p style={{ fontSize: 13, color: '#6B7280', marginBottom: 14, lineHeight: 1.6 }}>
        Please read the authorisation carefully. By acknowledging, you are providing the legal
        consent for {merchantName} to debit your bank account as described.
      </p>

      {mandateSummary && (
        <div style={{
          background: '#EFF6FF',
          border: '1px solid #BFDBFE',
          borderRadius: 10,
          padding: '14px 16px',
          marginBottom: 14,
        }}>
          <p style={{ fontSize: 11, color: '#1E40AF', fontWeight: 600, textTransform: 'uppercase', letterSpacing: 0.5, margin: 0, marginBottom: 8 }}>
            What you are authorising
          </p>
          <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '6px 12px', fontSize: 13 }}>
            {Object.entries(mandateSummary).map(([k, v]) => (
              <React.Fragment key={k}>
                <span style={{ color: '#6B7280', fontWeight: 500 }}>{labelFor(k)}:</span>
                <strong style={{ color: '#111827' }}>{v}</strong>
              </React.Fragment>
            ))}
          </div>
        </div>
      )}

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
        <span>I have read and accept the authorisation above. I am the account holder named, or duly authorised to act on their behalf.</span>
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
          Continue to sign
        </button>
        <button onClick={onCancel} style={{
          background: '#fff', color: '#6B7280',
          border: '1px solid #E5E7EB', borderRadius: 9,
          padding: '11px 22px', fontWeight: 500, fontSize: 14, cursor: 'pointer',
        }}>
          Decline
        </button>
      </div>

      <p style={{ fontSize: 11, color: '#9CA3AF', marginTop: 14, lineHeight: 1.5 }}>
        Your acceptance, the exact authorisation text shown, and the mandate details above are recorded together in a tamper-evident audit log.
      </p>
    </div>
  );
}

function labelFor(key) {
  const map = {
    account_holder_name: 'Account holder',
    id_number: 'ID number',
    account_number: 'Account number',
    branch_code: 'Branch code',
    amount: 'Amount',
    frequency: 'Frequency',
    first_action_date: 'First debit date',
  };
  return map[key] || key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
}

const card = {
  background: '#fff',
  borderRadius: 16,
  border: '1px solid #E5E7EB',
  padding: '24px 28px',
  maxWidth: 640,
  margin: '0 auto',
};
