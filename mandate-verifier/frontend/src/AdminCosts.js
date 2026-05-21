import React, { useEffect, useState } from 'react';
import { api } from './auth';

const fmt = (cents) => `R${(cents / 100).toFixed(2)}`;

export default function AdminCosts({ user }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [companies, setCompanies] = useState([]);
  const [filterCompanyId, setFilterCompanyId] = useState('');

  useEffect(() => {
    api.get('/admin/companies').then(r => setCompanies(r.data));
  }, []);

  useEffect(() => {
    setLoading(true);
    const q = filterCompanyId ? `?company_id=${filterCompanyId}` : '';
    api.get(`/admin/costs${q}`).then(r => setData(r.data)).finally(() => setLoading(false));
  }, [filterCompanyId]);

  if (loading || !data) return <div style={card}><p style={{ color: '#9CA3AF' }}>Loading…</p></div>;

  const margin = data.margin;
  const marginColor = margin.amount_cents >= 0 ? '#16A34A' : '#DC2626';

  return (
    <div style={card}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4, flexWrap: 'wrap', gap: 8 }}>
        <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0 }}>Costs &amp; margin</h2>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <select value={filterCompanyId} onChange={e => setFilterCompanyId(e.target.value)} style={{ padding: '6px 10px', border: '1px solid #D1D5DB', borderRadius: 8, fontSize: 12, fontFamily: 'inherit' }}>
            <option value="">All companies</option>
            {companies.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <span style={{ fontSize: 12, color: '#9CA3AF' }}>{data.period}</span>
        </div>
      </div>
      <p style={{ fontSize: 12, color: '#6B7280', marginBottom: 20 }}>
        {filterCompanyId ? `Costs and revenue for the selected company.` : `Full P&L across all companies — includes infrastructure costs.`}
      </p>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(200px,1fr))', gap: 12, marginBottom: 24 }}>
        <Stat label="Revenue" value={fmt(data.revenue.total_cents)} />
        <Stat label="Costs" value={fmt(data.costs.total_cents)} />
        <Stat label="Margin" value={fmt(margin.amount_cents)} accent={marginColor} sub={`${margin.percentage}%`} />
      </div>

      <SectionTitle>Verifications this month</SectionTitle>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12, marginBottom: 24 }}>
        <MiniStat label="Voice" value={data.verifications.voice} />
        <MiniStat label="PDF" value={data.verifications.pdf} />
        <MiniStat label="Total" value={data.verifications.total} />
      </div>

      <SectionTitle>Cost breakdown</SectionTitle>
      <table style={tbl}>
        <thead><tr style={{ background: '#F8F9FB', textAlign: 'left' }}>
          <th style={th}>Cost item</th>
          <th style={th}>Provider</th>
          <th style={{ ...th, textAlign: 'right' }}>Rate</th>
          <th style={{ ...th, textAlign: 'right' }}>Volume</th>
          <th style={{ ...th, textAlign: 'right' }}>Total</th>
        </tr></thead>
        <tbody>
          <CostRow label="Voice transcription" provider="OpenAI" color="#10A37F" rate={`${fmt(data.rates.voice_transcription_cents)}/voice`} volume={data.verifications.voice} total={data.costs.transcription_cents} />
          <CostRow label="PDF OCR (Vision)" provider="Anthropic" color="#D97757" rate={`${fmt(data.rates.ocr_per_page_cents)}/page`} volume={data.verifications.pdf} total={data.costs.ocr_cents} />
          <CostRow label="Field extraction" provider="Anthropic" color="#D97757" rate={`${fmt(data.rates.extraction_cents)}/mandate`} volume={data.verifications.total} total={data.costs.extraction_cents} />
          {data.costs.infra_cents > 0 && (
            <CostRow label="Hosting & infrastructure" provider="Railway" color="#9333EA" rate={`${fmt(data.rates.railway_monthly_cents)}/month`} volume="fixed" total={data.costs.infra_cents} />
          )}
          <tr style={{ background: '#F8F9FB' }}>
            <td style={{ ...td, fontWeight: 600 }} colSpan="4">Total monthly costs</td>
            <td style={{ ...tdRightBold, color: '#DC2626' }}>{fmt(data.costs.total_cents)}</td>
          </tr>
        </tbody>
      </table>

      <SectionTitle style={{ marginTop: 28 }}>Revenue breakdown</SectionTitle>
      <table style={tbl}>
        <thead><tr style={{ background: '#F8F9FB', textAlign: 'left' }}>
          <th style={th}>Stream</th><th style={{ ...th, textAlign: 'right' }}>Amount</th>
        </tr></thead>
        <tbody>
          <RevRow label="Monthly subscription fees" sub="Recurring per company" amount={data.revenue.monthly_fees_cents} />
          <RevRow label="Per-user fees" sub="Active user count × rate" amount={data.revenue.user_fees_cents} />
          <RevRow label="Voice mandates" sub={`${data.verifications.voice} × company rate`} amount={data.revenue.voice_mandate_cents} />
          <RevRow label="PDF mandates" sub={`${data.verifications.pdf} × company rate`} amount={data.revenue.pdf_mandate_cents} />
          <tr style={{ background: '#F8F9FB' }}>
            <td style={{ ...td, fontWeight: 600 }}>Total revenue</td>
            <td style={{ ...tdRightBold, color: '#16A34A' }}>{fmt(data.revenue.total_cents)}</td>
          </tr>
        </tbody>
      </table>

      {data.per_company && data.per_company.length > 0 && (
        <>
          <SectionTitle style={{ marginTop: 28 }}>Per-company breakdown</SectionTitle>
          <table style={tbl}>
            <thead><tr style={{ background: '#F8F9FB', textAlign: 'left' }}>
              <th style={th}>Company</th>
              <th style={{ ...th, textAlign: 'right' }}>Voice / PDF</th>
              <th style={{ ...th, textAlign: 'right' }}>Users</th>
              <th style={{ ...th, textAlign: 'right' }}>Revenue</th>
              <th style={{ ...th, textAlign: 'right' }}>LLM cost</th>
              <th style={{ ...th, textAlign: 'right' }}>Margin</th>
            </tr></thead>
            <tbody>
              {data.per_company.map(c => (
                <tr key={c.company_id} style={{ borderBottom: '0.5px solid #F3F4F6', opacity: c.is_active ? 1 : 0.5 }}>
                  <td style={td}><strong>{c.company_name}</strong>{!c.is_active && <span style={{ marginLeft: 6, fontSize: 10, color: '#DC2626' }}>(inactive)</span>}</td>
                  <td style={tdRight}>{c.voice_count} / {c.pdf_count}</td>
                  <td style={tdRight}>{c.active_users}</td>
                  <td style={tdRightBold}>{fmt(c.revenue_cents)}</td>
                  <td style={tdRight}>{fmt(c.cost_cents)}</td>
                  <td style={{ ...tdRightBold, color: c.margin_cents >= 0 ? '#16A34A' : '#DC2626' }}>{fmt(c.margin_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <div style={{ marginTop: 24, padding: '16px 20px', background: marginColor + '10', borderRadius: 10, border: `1px solid ${marginColor}40` }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <p style={{ fontSize: 11, color: '#6B7280', textTransform: 'uppercase', margin: 0, letterSpacing: 0.5 }}>Net margin</p>
            <p style={{ fontSize: 26, fontWeight: 700, color: marginColor, margin: '4px 0 0 0' }}>{fmt(margin.amount_cents)}</p>
          </div>
          <div style={{ textAlign: 'right' }}>
            <p style={{ fontSize: 11, color: '#6B7280', textTransform: 'uppercase', margin: 0, letterSpacing: 0.5 }}>Margin %</p>
            <p style={{ fontSize: 26, fontWeight: 700, color: marginColor, margin: '4px 0 0 0' }}>{margin.percentage}%</p>
          </div>
        </div>
      </div>

      <p style={{ fontSize: 11, color: '#9CA3AF', marginTop: 16, lineHeight: 1.6 }}>
        ⓘ Cost rates editable in <strong>Settings → Cost rates</strong>.
      </p>
    </div>
  );
}

function CostRow({ label, provider, color, rate, volume, total }) {
  return <tr style={{ borderBottom: '0.5px solid #F3F4F6' }}>
    <td style={td}><strong>{label}</strong></td>
    <td style={td}><span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}><span style={{ width: 8, height: 8, borderRadius: '50%', background: color }} />{provider}</span></td>
    <td style={tdRight}>{rate}</td>
    <td style={tdRight}>{volume}</td>
    <td style={tdRightBold}>{fmt(total)}</td>
  </tr>;
}
function RevRow({ label, sub, amount }) {
  return <tr style={{ borderBottom: '0.5px solid #F3F4F6' }}>
    <td style={td}><strong>{label}</strong><br /><span style={{ fontSize: 11, color: '#9CA3AF' }}>{sub}</span></td>
    <td style={tdRightBold}>{fmt(amount)}</td>
  </tr>;
}
function Stat({ label, value, accent, sub }) {
  return <div style={{ background: accent ? `${accent}10` : '#F8F9FB', borderRadius: 10, padding: '16px 18px', border: accent ? `1px solid ${accent}40` : '1px solid #E5E7EB' }}>
    <p style={{ fontSize: 11, color: '#6B7280', textTransform: 'uppercase', margin: 0, marginBottom: 6, letterSpacing: 0.5 }}>{label}</p>
    <p style={{ fontSize: 22, fontWeight: 600, margin: 0, color: accent || '#111827' }}>{value}</p>
    {sub && <p style={{ fontSize: 12, color: accent || '#6B7280', margin: '2px 0 0 0' }}>{sub}</p>}
  </div>;
}
function MiniStat({ label, value }) {
  return <div style={{ textAlign: 'center', padding: '12px', background: '#F8F9FB', borderRadius: 8 }}>
    <p style={{ fontSize: 11, color: '#6B7280', margin: 0, marginBottom: 4 }}>{label}</p>
    <p style={{ fontSize: 20, fontWeight: 600, margin: 0 }}>{value}</p>
  </div>;
}
function SectionTitle({ children, style }) {
  return <p style={{ fontSize: 12, fontWeight: 600, color: '#374151', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 10, ...style }}>{children}</p>;
}

const card = { background: '#fff', borderRadius: 16, border: '1px solid #E5E7EB', padding: '20px 24px' };
const tbl = { width: '100%', borderCollapse: 'collapse', fontSize: 13 };
const th = { padding: '10px 12px', fontWeight: 500, fontSize: 11, color: '#6B7280', textTransform: 'uppercase', borderBottom: '1px solid #E5E7EB' };
const td = { padding: '12px', color: '#111827' };
const tdRight = { ...td, textAlign: 'right', color: '#6B7280' };
const tdRightBold = { ...td, textAlign: 'right', fontWeight: 600 };
