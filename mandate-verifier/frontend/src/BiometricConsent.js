import React, { useState } from 'react';

/**
 * BiometricConsent — explicit consent capture for special personal information
 * under POPIA section 26 (special PI) and section 27 (lawful processing of special PI).
 *
 * Two modes:
 *   - "full" (default): three-checkbox detailed consent (used when the merchant has
 *     NOT obtained upstream consent and is relying on R-Tech to capture it)
 *   - "brief": single-checkbox acknowledgement notice (used when the merchant
 *     attests they have obtained upstream consent, but R-Tech still wants a
 *     defence-in-depth audit record at the moment of biometric capture)
 *
 * Returns a ConsentRecord on agreement:
 *   { given: true,
 *     mode: 'full' | 'brief',
 *     consent_text: <exact text shown>,
 *     types: ['voice'|'signature'],
 *     consented_at: ISO string }
 *
 * Props:
 *   biometricTypes: array of strings — which biometrics will be captured
 *   merchantName: name of the Responsible Party
 *   mode: 'full' | 'brief' (defaults to 'full')
 *   briefNoticeText: optional override for the brief-mode notice text
 *   onConsentGiven(record): called when user confirms
 *   onCancel: called when user clicks cancel
 */
export default function BiometricConsent({
  biometricTypes = ['signature'],
  merchantName = 'the merchant',
  mode = 'full',
  briefNoticeText = null,
  onConsentGiven,
  onCancel,
}) {
  const [agree1, setAgree1] = useState(false);
  const [agree2, setAgree2] = useState(false);
  const [agree3, setAgree3] = useState(false);
  const [briefAck, setBriefAck] = useState(false);

  const types = biometricTypes.map(t => t === 'voice' ? 'a voice recording' : 'a digital or drawn signature').join(' and ');

  // ── BRIEF mode ──
  if (mode === 'brief') {
    const notice = briefNoticeText && briefNoticeText.trim().length > 0
      ? briefNoticeText
      : (
        `By signing or recording your voice, you are providing biometric data — ` +
        `which POPIA classifies as special personal information. ${merchantName} ` +
        `confirms they have your consent to process this. R-Tech will capture and ` +
        `transmit it to ${merchantName} securely; we do not retain it after this session.`
      );
    return (
      <div style={card}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
          <span style={{ fontSize: 20 }}>🛡</span>
          <h2 style={{ fontSize: 16, fontWeight: 600, margin: 0 }}>Biometric processing notice</h2>
        </div>
        <p style={{ fontSize: 13, color: '#374151', lineHeight: 1.6, marginBottom: 14 }}>
          {notice}
        </p>
        <label style={{ display: 'flex', alignItems: 'flex-start', gap: 10, cursor: 'pointer', fontSize: 13, lineHeight: 1.5, marginBottom: 16 }}>
          <input type="checkbox" checked={briefAck} onChange={e => setBriefAck(e.target.checked)} style={{ marginTop: 3, flexShrink: 0 }} />
          <span>I acknowledge this notice and consent to {merchantName} processing my {types} for this mandate.</span>
        </label>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            onClick={() => briefAck && onConsentGiven({
              given: true, mode: 'brief',
              consent_text: notice, types: biometricTypes,
              consented_at: new Date().toISOString(),
            })}
            disabled={!briefAck}
            style={{
              background: briefAck ? '#111827' : '#D1D5DB', color: '#fff',
              border: 'none', borderRadius: 9, padding: '10px 22px',
              fontWeight: 600, fontSize: 14, cursor: briefAck ? 'pointer' : 'not-allowed',
            }}
          >Continue</button>
          <button onClick={onCancel} style={{
            background: '#fff', color: '#6B7280', border: '1px solid #E5E7EB',
            borderRadius: 9, padding: '10px 22px', fontWeight: 500, fontSize: 14, cursor: 'pointer',
          }}>Cancel</button>
        </div>
        <p style={{ fontSize: 11, color: '#9CA3AF', marginTop: 12, lineHeight: 1.5 }}>
          This acknowledgement and the exact text shown are recorded in a tamper-evident audit log.
        </p>
      </div>
    );
  }

  // ── FULL mode ──
  const allAgreed = agree1 && agree2 && agree3;

  // The exact consent text shown to the user — also captured in the audit record
  const declarationText = (
    `I confirm that I have read and understood the following:\n\n` +
    `1) ${merchantName} (the responsible party) and R-Tech (acting as their operator) will capture ${types} from me as part of authorising this debit-order mandate.\n\n` +
    `2) Voice recordings and signatures are classed as special personal information ("biometric data") under section 26 of the Protection of Personal Information Act (POPIA), and processing requires my explicit consent.\n\n` +
    `3) The biometric data captured will be: (a) used only to verify and audit this mandate, (b) transmitted from R-Tech to ${merchantName} via secure channels, (c) not retained by R-Tech beyond the duration of this capture session, and (d) retained by ${merchantName} for the period stated in their privacy notice.\n\n` +
    `4) I have the right to withdraw this consent at any time by contacting ${merchantName}, and I have the rights granted to me under Chapter 3 of POPIA (access, correction, deletion, objection).\n\n` +
    `By ticking the boxes below and proceeding, I freely and specifically consent to this processing.`
  );

  const handleConfirm = () => {
    if (!allAgreed) return;
    onConsentGiven({
      given: true,
      mode: 'full',
      consent_text: declarationText,
      types: biometricTypes,
      consented_at: new Date().toISOString(),
    });
  };

  return (
    <div style={card}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
        <span style={{ fontSize: 22 }}>🛡</span>
        <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0 }}>Biometric data consent</h2>
      </div>
      <p style={{ fontSize: 13, color: '#6B7280', marginBottom: 16, lineHeight: 1.6 }}>
        Before we capture your {types}, we need your explicit consent under section 26 of the Protection of Personal Information Act (POPIA). Please read the declaration below and tick all three boxes if you agree.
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
        maxHeight: 280,
        overflowY: 'auto',
      }}>
        {declarationText}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 18 }}>
        <Check checked={agree1} onChange={setAgree1}
          label="I understand what biometric data is being captured and why." />
        <Check checked={agree2} onChange={setAgree2}
          label="I have read and accept the four-point declaration above." />
        <Check checked={agree3} onChange={setAgree3}
          label={`I freely and specifically consent to ${merchantName} and R-Tech processing my biometric data for this mandate.`} />
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button
          onClick={handleConfirm}
          disabled={!allAgreed}
          style={{
            background: allAgreed ? '#111827' : '#D1D5DB',
            color: '#fff', border: 'none', borderRadius: 9,
            padding: '11px 22px', fontWeight: 600, fontSize: 14,
            cursor: allAgreed ? 'pointer' : 'not-allowed',
          }}
        >
          I consent — continue
        </button>
        <button onClick={onCancel} style={{
          background: '#fff', color: '#6B7280',
          border: '1px solid #E5E7EB', borderRadius: 9,
          padding: '11px 22px', fontWeight: 500, fontSize: 14, cursor: 'pointer',
        }}>
          I do not consent
        </button>
      </div>

      <p style={{ fontSize: 11, color: '#9CA3AF', marginTop: 14, lineHeight: 1.5 }}>
        Your choice and the exact text shown above are recorded in our audit log with a timestamp. You may withdraw your consent at any time by contacting {merchantName}.
      </p>
    </div>
  );
}

function Check({ checked, onChange, label }) {
  return (
    <label style={{ display: 'flex', alignItems: 'flex-start', gap: 10, cursor: 'pointer', fontSize: 13, lineHeight: 1.5 }}>
      <input
        type="checkbox"
        checked={checked}
        onChange={e => onChange(e.target.checked)}
        style={{ marginTop: 3, flexShrink: 0 }}
      />
      <span>{label}</span>
    </label>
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
