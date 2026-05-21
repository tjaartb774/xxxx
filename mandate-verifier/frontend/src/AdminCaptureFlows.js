import React, { useEffect, useState } from 'react';
import { api } from './auth';

const FIELD_TYPES = [
  { value: 'text', label: 'Text' },
  { value: 'number', label: 'Number' },
  { value: 'amount', label: 'Amount (R)' },
  { value: 'date', label: 'Date' },
  { value: 'id_number', label: 'SA ID number' },
  { value: 'account_number', label: 'Bank account number' },
  { value: 'bank_branch', label: 'Bank branch code' },
  { value: 'select', label: 'Dropdown' },
];

const DEFAULT_FIELDS = [
  { key: 'account_holder_name', label: 'Account holder name', type: 'text', required: true },
  { key: 'id_number', label: 'SA ID number', type: 'id_number', required: true },
  { key: 'account_number', label: 'Bank account number', type: 'account_number', required: true },
  { key: 'branch_code', label: 'Branch code', type: 'bank_branch', required: true },
  { key: 'amount', label: 'Debit amount', type: 'amount', required: true },
  { key: 'frequency', label: 'Frequency', type: 'select', required: true, options: ['Monthly', 'Weekly', 'Once-off', 'Annually'] },
  { key: 'first_action_date', label: 'First action date', type: 'date', required: true },
];

export default function AdminCaptureFlows({ user }) {
  const [flows, setFlows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(null); // null = list view, {} = create, {id...} = edit
  const [companies, setCompanies] = useState([]);
  const [requirements, setRequirements] = useState([]);
  const [providers, setProviders] = useState({ avs: [], id_verification: [], cipc: [] });
  const [secretJustCreated, setSecretJustCreated] = useState(null);

  const isSuper = user?.role === 'super_admin';

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.get('/capture/flows');
      setFlows(r.data);
    } catch (e) { console.error(e); }
    finally { setLoading(false); }
  };

  useEffect(() => {
    load();
    api.get('/capture/providers').then(r => setProviders(r.data)).catch(() => {});
    if (isSuper) {
      api.get('/admin/companies').then(r => setCompanies(r.data)).catch(() => {});
    }
  }, []);

  const startCreate = () => {
    setEditing({
      name: '',
      fields_json: DEFAULT_FIELDS,
      requirement_id: null,
      webhook_url: '',
      webhook_active: true,
      enable_signature: true,
      enable_otp: false,
      enable_voice_consent: false,
      enable_avs: false,
      enable_id_verification: false,
      enable_cipc: false,
      brand_logo_url: null,
      brand_primary_colour: null,
      brand_terms_text: '',
      privacy_disclosure_text: '',
      mandate_authorisation_text: '',
      biometric_consent_already_obtained: false,
      is_active: true,
      _company_id: user?.company_id || null,
    });
  };

  const startEdit = async (id) => {
    try {
      const r = await api.get(`/capture/flows/${id}`);
      setEditing(r.data);
      // Load requirements for this company
      api.get('/my-requirements').then(rr => setRequirements(rr.data)).catch(() => {});
    } catch (e) { alert('Could not load flow: ' + (e.response?.data?.detail || e.message)); }
  };

  const save = async () => {
    if (!editing.name?.trim()) { alert('Flow name is required'); return; }
    if (!editing.webhook_url?.trim()) { alert('Webhook URL is required'); return; }

    const payload = {
      name: editing.name,
      fields_json: editing.fields_json || [],
      requirement_id: editing.requirement_id || null,
      webhook_url: editing.webhook_url,
      webhook_active: editing.webhook_active ?? true,
      enable_signature: editing.enable_signature,
      enable_otp: editing.enable_otp,
      enable_voice_consent: editing.enable_voice_consent,
      enable_avs: editing.enable_avs,
      enable_id_verification: editing.enable_id_verification,
      enable_cipc: editing.enable_cipc,
      brand_logo_url: editing.brand_logo_url || null,
      brand_primary_colour: editing.brand_primary_colour || null,
      brand_terms_text: editing.brand_terms_text || null,
      privacy_disclosure_text: editing.privacy_disclosure_text || null,
      mandate_authorisation_text: editing.mandate_authorisation_text || null,
      biometric_consent_already_obtained: !!editing.biometric_consent_already_obtained,
      is_active: editing.is_active,
    };

    try {
      let r;
      if (editing.id) {
        r = await api.patch(`/capture/flows/${editing.id}`, payload);
      } else {
        const params = isSuper && editing._company_id ? `?company_id=${editing._company_id}` : '';
        r = await api.post(`/capture/flows${params}`, payload);
        if (r.data.webhook_secret_once) {
          setSecretJustCreated(r.data.webhook_secret_once);
        }
      }
      await load();
      setEditing(null);
    } catch (e) {
      alert('Save failed: ' + (e.response?.data?.detail || e.message));
    }
  };

  const remove = async (flow) => {
    if (!window.confirm(`Delete flow "${flow.name}"? Captures recorded for this flow will be removed too.`)) return;
    try {
      await api.delete(`/capture/flows/${flow.id}`);
      await load();
    } catch (e) { alert('Delete failed: ' + (e.response?.data?.detail || e.message)); }
  };

  const rotateSecret = async (flow) => {
    if (!window.confirm(`Rotate webhook secret for "${flow.name}"? The current secret will stop working immediately.`)) return;
    try {
      const r = await api.post(`/capture/flows/${flow.id}/rotate-secret`);
      setSecretJustCreated(r.data.webhook_secret);
    } catch (e) { alert('Rotate failed: ' + (e.response?.data?.detail || e.message)); }
  };

  const copy = (text) => {
    navigator.clipboard?.writeText(text);
  };

  const loadConsentTemplates = async () => {
    try {
      const r = await api.get('/capture/consent-templates');
      const t = r.data;
      setEditing(prev => ({
        ...prev,
        privacy_disclosure_text: prev.privacy_disclosure_text?.trim()
          ? (window.confirm('Replace existing privacy disclosure text with the default template?') ? t.privacy_disclosure : prev.privacy_disclosure_text)
          : t.privacy_disclosure,
        mandate_authorisation_text: prev.mandate_authorisation_text?.trim()
          ? (window.confirm('Replace existing mandate authorisation text with the default template?') ? t.mandate_authorisation : prev.mandate_authorisation_text)
          : t.mandate_authorisation,
      }));
    } catch (e) {
      alert('Could not load templates: ' + (e.response?.data?.detail || e.message));
    }
  };

  // ── Field editor for the form-builder section ──
  const updateField = (idx, patch) => {
    const next = [...editing.fields_json];
    next[idx] = { ...next[idx], ...patch };
    setEditing({ ...editing, fields_json: next });
  };
  const addField = () => {
    setEditing({
      ...editing,
      fields_json: [...(editing.fields_json || []), { key: '', label: '', type: 'text', required: false }],
    });
  };
  const removeField = (idx) => {
    const next = [...editing.fields_json];
    next.splice(idx, 1);
    setEditing({ ...editing, fields_json: next });
  };
  const moveField = (idx, dir) => {
    const next = [...editing.fields_json];
    const target = idx + dir;
    if (target < 0 || target >= next.length) return;
    [next[idx], next[target]] = [next[target], next[idx]];
    setEditing({ ...editing, fields_json: next });
  };

  // ── Secret modal ──
  if (secretJustCreated) {
    return (
      <div style={card}>
        <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0, marginBottom: 6 }}>Save this webhook secret</h2>
        <p style={{ fontSize: 13, color: '#6B7280', marginBottom: 16 }}>
          This secret will be used to sign webhook requests so your endpoint can verify they came from R-Tech. <strong>It is shown only once.</strong> Store it in your secrets manager now — it cannot be retrieved later.
        </p>
        <pre style={{ background: '#0F172A', color: '#F8FAFC', borderRadius: 8, padding: 14, fontSize: 13, wordBreak: 'break-all', whiteSpace: 'pre-wrap' }}>
          {secretJustCreated}
        </pre>
        <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
          <button onClick={() => copy(secretJustCreated)} style={btnSecondary}>Copy to clipboard</button>
          <button onClick={() => setSecretJustCreated(null)} style={btnPrimary}>I've saved it</button>
        </div>
      </div>
    );
  }

  // ── Editing screen ──
  if (editing) {
    return (
      <div style={card}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 18 }}>
          <button onClick={() => setEditing(null)} style={btnGhost}>← Back</button>
          <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0 }}>
            {editing.id ? 'Edit capture flow' : 'New capture flow'}
          </h2>
        </div>

        <Section title="Basics">
          <Row>
            {isSuper && !editing.id && (
              <Field label="Company" full>
                <select
                  value={editing._company_id || ''}
                  onChange={e => setEditing({ ...editing, _company_id: parseInt(e.target.value) || null })}
                  style={inp}
                >
                  <option value="">Select company…</option>
                  {companies.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </Field>
            )}
            <Field label="Flow name" full>
              <input type="text" value={editing.name} onChange={e => setEditing({ ...editing, name: e.target.value })}
                placeholder="e.g. Acme Bank — Loan signup" style={inp} />
            </Field>
          </Row>
          {editing.id && (
            <Row>
              <Field label="Capture URL" full>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input value={editing.capture_url} readOnly style={{ ...inp, background: '#F8F9FB', flex: 1 }} />
                  <button onClick={() => copy(editing.capture_url)} style={btnSecondary}>Copy</button>
                </div>
              </Field>
            </Row>
          )}
          {editing.id && (
            <Row>
              <Field label="Embed snippet" full>
                <textarea value={editing.embed_snippet} readOnly rows={2}
                  style={{ ...inp, background: '#F8F9FB', fontFamily: 'monospace', fontSize: 12, resize: 'vertical' }} />
              </Field>
            </Row>
          )}
          <Row>
            <Field label="Active">
              <Toggle checked={editing.is_active} onChange={v => setEditing({ ...editing, is_active: v })} />
            </Field>
          </Row>
        </Section>

        <Section title="Mandate fields">
          <p style={{ fontSize: 11, color: '#6B7280', marginTop: -6, marginBottom: 10 }}>
            What the customer fills in. Order shown is the order they appear on the form.
          </p>
          {(editing.fields_json || []).map((f, idx) => (
            <div key={idx} style={{ display: 'grid', gridTemplateColumns: '120px 1fr 130px 70px 110px', gap: 8, alignItems: 'center', marginBottom: 8 }}>
              <input type="text" value={f.key} onChange={e => updateField(idx, { key: e.target.value })}
                placeholder="key" style={{ ...inp, fontFamily: 'monospace', fontSize: 12 }} />
              <input type="text" value={f.label} onChange={e => updateField(idx, { label: e.target.value })}
                placeholder="Label shown to customer" style={inp} />
              <select value={f.type} onChange={e => updateField(idx, { type: e.target.value })} style={inp}>
                {FIELD_TYPES.map(ft => <option key={ft.value} value={ft.value}>{ft.label}</option>)}
              </select>
              <label style={{ fontSize: 11, color: '#6B7280', display: 'flex', alignItems: 'center', gap: 4, justifyContent: 'center' }}>
                <input type="checkbox" checked={f.required} onChange={e => updateField(idx, { required: e.target.checked })} /> req
              </label>
              <div style={{ display: 'flex', gap: 4 }}>
                <button onClick={() => moveField(idx, -1)} style={miniBtn}>↑</button>
                <button onClick={() => moveField(idx, 1)} style={miniBtn}>↓</button>
                <button onClick={() => removeField(idx)} style={{ ...miniBtn, color: '#DC2626' }}>×</button>
              </div>
            </div>
          ))}
          <button onClick={addField} style={btnSecondary}>+ Add field</button>
        </Section>

        <Section title="Webhook delivery">
          <p style={{ fontSize: 11, color: '#6B7280', marginTop: -6, marginBottom: 10 }}>
            R-Tech does not store captured personal data. After signing, the mandate package is POSTed to your webhook. You must respond 2xx within 30 seconds.
          </p>
          <Row>
            <Field label="Webhook URL" full>
              <input type="url" value={editing.webhook_url || ''} onChange={e => setEditing({ ...editing, webhook_url: e.target.value })}
                placeholder="https://api.acmebank.co.za/mandates/inbound" style={inp} />
            </Field>
          </Row>
          <Row>
            <Field label="Webhook active">
              <Toggle checked={editing.webhook_active} onChange={v => setEditing({ ...editing, webhook_active: v })} />
            </Field>
            {editing.id && editing.has_webhook_secret && (
              <Field label="Webhook secret" full>
                <button onClick={() => rotateSecret(editing)} style={btnSecondary}>Rotate secret</button>
              </Field>
            )}
          </Row>
        </Section>

        <Section title="Signing methods">
          <p style={{ fontSize: 11, color: '#6B7280', marginTop: -6, marginBottom: 10 }}>
            Which consent mechanisms this flow offers the signer. At least one must be enabled.
          </p>
          <Row>
            <Field label="Drawn signature"><Toggle checked={editing.enable_signature} onChange={v => setEditing({ ...editing, enable_signature: v })} /></Field>
            <Field label="OTP (SMS)"><Toggle checked={editing.enable_otp} onChange={v => setEditing({ ...editing, enable_otp: v })} /></Field>
            <Field label="Voice consent"><Toggle checked={editing.enable_voice_consent} onChange={v => setEditing({ ...editing, enable_voice_consent: v })} /></Field>
          </Row>
        </Section>

        <Section title="Inline checks at capture time">
          <p style={{ fontSize: 11, color: '#6B7280', marginTop: -6, marginBottom: 10 }}>
            Optional external checks run during capture. Each enabled check is billed per call.
          </p>
          <Row>
            <Field label="AVS (bank account verification)">
              <Toggle checked={editing.enable_avs} onChange={v => setEditing({ ...editing, enable_avs: v })} />
            </Field>
            <Field label="SA ID verification">
              <Toggle checked={editing.enable_id_verification} onChange={v => setEditing({ ...editing, enable_id_verification: v })} />
            </Field>
            <Field label="CIPC company check">
              <Toggle checked={editing.enable_cipc} onChange={v => setEditing({ ...editing, enable_cipc: v })} />
            </Field>
          </Row>
          <p style={{ fontSize: 11, color: '#9CA3AF', marginTop: 6 }}>
            Active providers — AVS: {providers.avs?.find(p => p.available)?.name || 'mock'} · ID: {providers.id_verification?.find(p => p.available)?.name || 'mock'} · CIPC: {providers.cipc?.find(p => p.available)?.name || 'mock'}
          </p>
        </Section>

        <Section title="Consent text (POPIA)">
          <p style={{ fontSize: 11, color: '#6B7280', marginTop: -6, marginBottom: 10 }}>
            What the data subject sees in the capture flow. As Responsible Party, YOU are responsible for this content. Lawyer review recommended.
            <button type="button" onClick={loadConsentTemplates}
              style={{ marginLeft: 8, background: 'transparent', border: 'none', color: '#2563EB', cursor: 'pointer', padding: 0, fontSize: 11, fontWeight: 500, textDecoration: 'underline' }}>
              Load default templates
            </button>
          </p>

          <Row>
            <Field label="Privacy disclosure (POPIA s.18) — shown FIRST, before any data is captured" full>
              <textarea
                value={editing.privacy_disclosure_text || ''}
                onChange={e => setEditing({ ...editing, privacy_disclosure_text: e.target.value })}
                placeholder="Who you are, what data you collect, why, where it goes, retention, and POPIA rights…"
                rows={6}
                style={{ ...inp, resize: 'vertical', fontFamily: 'inherit' }}
              />
              <p style={{ fontSize: 10, color: '#9CA3AF', margin: '3px 0 0 0' }}>
                {(editing.privacy_disclosure_text || '').length} characters · Leave blank to use a generic fallback (not recommended for production).
              </p>
            </Field>
          </Row>

          <Row>
            <Field label="Mandate authorisation declaration — the legal consent the user is signing" full>
              <textarea
                value={editing.mandate_authorisation_text || ''}
                onChange={e => setEditing({ ...editing, mandate_authorisation_text: e.target.value })}
                placeholder="I authorise [merchant] to debit my account… Standard PASA-style declaration text…"
                rows={6}
                style={{ ...inp, resize: 'vertical', fontFamily: 'inherit' }}
              />
              <p style={{ fontSize: 10, color: '#9CA3AF', margin: '3px 0 0 0' }}>
                {(editing.mandate_authorisation_text || '').length} characters
              </p>
            </Field>
          </Row>

          {(editing.enable_signature || editing.enable_voice_consent) && (
            <div style={{ background: '#FFFBEB', border: '1px solid #FDE68A', borderRadius: 8, padding: '10px 12px', marginTop: 8 }}>
              <p style={{ fontSize: 12, color: '#92400E', margin: 0, marginBottom: 8, fontWeight: 600 }}>
                Biometric consent (special PI under POPIA s.26)
              </p>
              <p style={{ fontSize: 11, color: '#92400E', margin: 0, marginBottom: 10, lineHeight: 1.5 }}>
                Voice recordings and signatures are special personal information and require explicit consent. Choose how that consent is handled:
              </p>
              <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, cursor: 'pointer', fontSize: 12, color: '#92400E', lineHeight: 1.5 }}>
                <input type="checkbox"
                  checked={!!editing.biometric_consent_already_obtained}
                  onChange={e => setEditing({ ...editing, biometric_consent_already_obtained: e.target.checked })}
                  style={{ marginTop: 2, flexShrink: 0 }} />
                <span>
                  <strong>I (the merchant) attest that biometric consent has been obtained upstream</strong> (e.g. in my own onboarding flow before redirecting to R-Tech). R-Tech will show a brief acknowledgement notice and capture a confirmation tickbox at the moment of biometric capture, as a defence-in-depth audit step.
                  <br />
                  <em>If unticked, R-Tech shows the full three-checkbox biometric consent component instead.</em>
                </span>
              </label>
            </div>
          )}
        </Section>

        <Section title="Branding (optional)">
          <p style={{ fontSize: 11, color: '#6B7280', marginTop: -6, marginBottom: 10 }}>
            Override your default company branding for this specific flow. Leave blank to inherit.
          </p>
          <Row>
            <Field label="Logo URL" full>
              <input type="url" value={editing.brand_logo_url || ''} onChange={e => setEditing({ ...editing, brand_logo_url: e.target.value })}
                placeholder="https://example.com/logo.png" style={inp} />
            </Field>
            <Field label="Primary colour">
              <input type="text" value={editing.brand_primary_colour || ''} onChange={e => setEditing({ ...editing, brand_primary_colour: e.target.value })}
                placeholder="#2563EB" style={{ ...inp, fontFamily: 'monospace' }} />
            </Field>
          </Row>
          <Row>
            <Field label="Custom terms / declaration text" full>
              <textarea value={editing.brand_terms_text || ''} onChange={e => setEditing({ ...editing, brand_terms_text: e.target.value })}
                placeholder="The customer reads and confirms this text before signing…" rows={3} style={{ ...inp, resize: 'vertical' }} />
            </Field>
          </Row>
        </Section>

        <div style={{ display: 'flex', gap: 8, marginTop: 18 }}>
          <button onClick={save} style={btnPrimary}>{editing.id ? 'Save changes' : 'Create flow'}</button>
          <button onClick={() => setEditing(null)} style={btnSecondary}>Cancel</button>
        </div>
      </div>
    );
  }

  // ── List view ──
  return (
    <div style={card}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16, flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0 }}>Capture flows</h2>
          <p style={{ fontSize: 12, color: '#6B7280', margin: '4px 0 0 0' }}>
            Compliant mandate-capture forms. Each flow has its own URL or embed code, branding, and webhook.
          </p>
        </div>
        <button onClick={startCreate} style={btnPrimary}>+ New flow</button>
      </div>

      {loading
        ? <p style={{ color: '#9CA3AF', fontSize: 13 }}>Loading…</p>
        : flows.length === 0
          ? <div style={{ textAlign: 'center', padding: '40px 20px', color: '#9CA3AF' }}>
              <p style={{ fontSize: 13, margin: 0 }}>No capture flows yet.</p>
              <p style={{ fontSize: 12, margin: '4px 0 0 0' }}>Create one to start capturing PASA-compliant mandates with AVS, ID and signature inline.</p>
            </div>
          : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {flows.map(f => (
                <div key={f.id} style={{ border: '1px solid #E5E7EB', borderRadius: 10, padding: '12px 14px', display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                  <div style={{ flex: 1, minWidth: 220 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 3 }}>
                      <span style={{ fontWeight: 600, fontSize: 14 }}>{f.name}</span>
                      {!f.is_active && <span style={{ fontSize: 10, padding: '1px 6px', background: '#FEE2E2', color: '#991B1B', borderRadius: 3, fontWeight: 600 }}>INACTIVE</span>}
                    </div>
                    <p style={{ fontSize: 12, color: '#6B7280', margin: 0, fontFamily: 'monospace', wordBreak: 'break-all' }}>{f.capture_url}</p>
                  </div>
                  <div style={{ display: 'flex', gap: 14, fontSize: 11, color: '#6B7280', flexWrap: 'wrap' }}>
                    <span><strong style={{ color: '#111827' }}>{f.total_captures}</strong> total</span>
                    <span><strong style={{ color: '#16A34A' }}>{f.successful_captures}</strong> signed</span>
                    <span>{f.fields_json.length} fields</span>
                  </div>
                  <div style={{ display: 'flex', gap: 4 }}>
                    {f.enable_avs && <Pill text="AVS" />}
                    {f.enable_id_verification && <Pill text="ID" />}
                    {f.enable_cipc && <Pill text="CIPC" />}
                    {f.enable_signature && <Pill text="Sign" colour="#16A34A" />}
                    {f.enable_otp && <Pill text="OTP" colour="#16A34A" />}
                    {f.enable_voice_consent && <Pill text="Voice" colour="#16A34A" />}
                  </div>
                  <div style={{ display: 'flex', gap: 4 }}>
                    <button onClick={() => copy(f.capture_url)} style={miniBtn} title="Copy URL">Copy URL</button>
                    <button onClick={() => startEdit(f.id)} style={miniBtn}>Edit</button>
                    <button onClick={() => remove(f)} style={{ ...miniBtn, color: '#DC2626' }}>Delete</button>
                  </div>
                </div>
              ))}
            </div>
          )
      }
    </div>
  );
}

// ── Sub-components ──
function Section({ title, children }) {
  return (
    <div style={{ marginBottom: 18, paddingBottom: 14, borderBottom: '0.5px solid #F3F4F6' }}>
      <h3 style={{ fontSize: 12, fontWeight: 600, color: '#6B7280', margin: '0 0 10px 0', textTransform: 'uppercase', letterSpacing: 0.5 }}>{title}</h3>
      {children}
    </div>
  );
}
function Row({ children }) { return <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 8 }}>{children}</div>; }
function Field({ label, children, full }) {
  return <div style={{ flex: full ? '1 1 100%' : '1 1 220px', minWidth: 200 }}>
    <label style={{ fontSize: 11, color: '#6B7280', display: 'block', marginBottom: 4 }}>{label}</label>
    {children}
  </div>;
}
function Toggle({ checked, onChange }) {
  return <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer', fontSize: 13 }}>
    <input type="checkbox" checked={!!checked} onChange={e => onChange(e.target.checked)} />
    <span style={{ color: checked ? '#16A34A' : '#6B7280' }}>{checked ? 'Enabled' : 'Disabled'}</span>
  </label>;
}
function Pill({ text, colour = '#2563EB' }) {
  return <span style={{ fontSize: 10, padding: '2px 7px', background: colour + '15', color: colour, borderRadius: 4, fontWeight: 600 }}>{text}</span>;
}

// ── Styles ──
const card = { background: '#fff', borderRadius: 16, border: '1px solid #E5E7EB', padding: '20px 24px' };
const inp = { padding: '8px 10px', border: '1px solid #D1D5DB', borderRadius: 8, fontSize: 13, fontFamily: 'inherit', width: '100%', boxSizing: 'border-box' };
const btnPrimary = { background: '#111827', color: '#fff', border: 'none', borderRadius: 8, padding: '9px 18px', fontWeight: 500, fontSize: 13, cursor: 'pointer' };
const btnSecondary = { background: '#fff', color: '#111827', border: '1px solid #E5E7EB', borderRadius: 8, padding: '8px 14px', fontWeight: 500, fontSize: 13, cursor: 'pointer' };
const btnGhost = { background: 'transparent', color: '#6B7280', border: 'none', padding: '4px 8px', cursor: 'pointer', fontSize: 13 };
const miniBtn = { background: '#F3F4F6', border: '1px solid #E5E7EB', borderRadius: 6, padding: '4px 8px', fontSize: 11, cursor: 'pointer', color: '#111827' };
