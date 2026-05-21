import React, { useState, useEffect } from 'react';

// ─────────────────────────────────────────────────────────────
// eyez ON YOU: marketing front-door + onboarding + payment
// Sits on top of the existing Mandate Verifier app.
// On signup completion, redirects to /login (existing app).
// ─────────────────────────────────────────────────────────────

// API base. Reads from CRA env var (set in Railway). Empty string = same origin.
const API_BASE = (typeof process !== 'undefined' && process.env && process.env.REACT_APP_API_URL) || '';

async function api(path, { method = 'GET', body, token } = {}) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  let payload = null;
  try { payload = await res.json(); } catch (e) { payload = null; }
  if (!res.ok) {
    const msg = (payload && (payload.detail || payload.message)) || `Request failed (${res.status})`;
    const err = new Error(msg);
    err.status = res.status;
    err.payload = payload;
    throw err;
  }
  return payload;
}


const BRAND = {
  cyan: '#1FB6E6',
  cyanDeep: '#0A8FBE',
  ink: '#0B0F14',
  inkSoft: '#1A2230',
  paper: '#FAFBFC',
  paperWarm: '#F4F6F8',
  line: '#E5E9EF',
  muted: '#6B7686',
};

// Pricing pulled from the platform's BYOK SaaS model in the codebase.
// Numbers are illustrative defaults; super-admin can override per company.
const PLANS = [
  {
    id: 'basic',
    name: 'Basic',
    tagline: 'For lean operators getting compliant.',
    monthly: 5000,
    perVoice: 0.50,
    perPdf: 0.30,
    perCapture: 'Add-on',
    seats: 'Up to 3 users',
    highlights: [
      'Voice + PDF mandate verification',
      'Bring-your-own OpenAI & Anthropic keys',
      'POPIA-aligned audit log',
      'Email support',
    ],
  },
  {
    id: 'growth',
    name: 'Growth',
    tagline: 'For scaling collections and payments teams.',
    monthly: 15000,
    perVoice: 0.50,
    perPdf: 0.30,
    perCapture: 'Included',
    seats: 'Up to 15 users',
    highlights: [
      'Everything in Basic',
      'Service 1 capture flows: links + QR',
      'AVS, SA ID, CIPC inline checks',
      'Priority support + Slack channel',
    ],
    featured: true,
  },
  {
    id: 'enterprise',
    name: 'Enterprise',
    tagline: 'For banks, TPPPs and high-volume agencies.',
    monthly: 50000,
    perVoice: 0.50,
    perPdf: 0.30,
    perCapture: 'Included',
    seats: 'Unlimited',
    highlights: [
      'Everything in Growth',
      'Custom mandate rulesets',
      'Dedicated CSM + 99.9% SLA',
      'On-premise / private cloud option',
    ],
  },
];

const fmtR = (n) =>
  'R' + n.toLocaleString('en-ZA', { minimumFractionDigits: 0, maximumFractionDigits: 0 });

// ─────────────────────────────────────────────────────────────
// Iris / aperture logo. Built in SVG so it scales clean
// Inspired by the eyez logo: cyan + black concentric arcs around an iris
// ─────────────────────────────────────────────────────────────
function IrisMark({ size = 40, animate = false }) {
  return (
    <svg
      viewBox="0 0 100 100"
      width={size}
      height={size}
      style={{ display: 'block', overflow: 'visible' }}
      aria-hidden="true"
    >
      {animate && (
        <defs>
          <style>{`
            @keyframes irisSpin { to { transform: rotate(360deg); } }
            .iris-outer { transform-origin: 50px 50px; animation: irisSpin 28s linear infinite; }
            .iris-inner { transform-origin: 50px 50px; animation: irisSpin 18s linear infinite reverse; }
          `}</style>
        </defs>
      )}
      {/* outer arcs: black */}
      <g className={animate ? 'iris-outer' : ''}>
        <path
          d="M 50 6 A 44 44 0 0 1 94 50"
          fill="none"
          stroke={BRAND.ink}
          strokeWidth="6"
          strokeLinecap="round"
        />
        <path
          d="M 50 94 A 44 44 0 0 1 6 50"
          fill="none"
          stroke={BRAND.ink}
          strokeWidth="6"
          strokeLinecap="round"
        />
      </g>
      {/* mid arcs: cyan */}
      <g className={animate ? 'iris-inner' : ''}>
        <path
          d="M 16 50 A 34 34 0 0 1 84 50"
          fill="none"
          stroke={BRAND.cyan}
          strokeWidth="7"
          strokeLinecap="round"
        />
        <path
          d="M 84 50 A 34 34 0 0 1 16 50"
          fill="none"
          stroke={BRAND.cyan}
          strokeWidth="7"
          strokeLinecap="round"
          opacity="0.45"
        />
      </g>
      {/* iris */}
      <circle cx="50" cy="50" r="20" fill="#fff" stroke={BRAND.ink} strokeWidth="1.5" />
      {/* pupil with quarter-cut for the "shutter" effect from the source logo */}
      <path
        d="M 50 36 A 14 14 0 1 1 50 64 A 14 14 0 0 1 50 36 Z M 50 36 L 50 50 L 64 50 A 14 14 0 0 0 50 36 Z"
        fill={BRAND.ink}
        fillRule="evenodd"
      />
    </svg>
  );
}

// Wordmark
function Wordmark({ size = 28 }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
      <IrisMark size={size} />
      <div style={{ display: 'flex', flexDirection: 'column', lineHeight: 1 }}>
        <span
          style={{
            fontFamily: '"Fraunces", "Cormorant Garamond", Georgia, serif',
            fontWeight: 600,
            fontSize: size * 0.78,
            letterSpacing: '-0.02em',
            color: BRAND.ink,
          }}
        >
          eyez
        </span>
        <span
          style={{
            fontFamily: '"JetBrains Mono", ui-monospace, monospace',
            fontSize: size * 0.26,
            letterSpacing: '0.22em',
            color: BRAND.muted,
            marginTop: 2,
          }}
        >
          ON&nbsp;YOU
        </span>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Step indicator for onboarding
// ─────────────────────────────────────────────────────────────
function Stepper({ current, steps }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontFamily: '"JetBrains Mono", monospace', fontSize: 11 }}>
      {steps.map((s, i) => {
        const active = i === current;
        const done = i < current;
        return (
          <React.Fragment key={s}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                padding: '6px 10px',
                borderRadius: 999,
                background: active ? BRAND.ink : done ? '#E8F6FC' : 'transparent',
                color: active ? '#fff' : done ? BRAND.cyanDeep : BRAND.muted,
                border: active ? `1px solid ${BRAND.ink}` : done ? `1px solid ${BRAND.cyan}` : `1px solid ${BRAND.line}`,
                transition: 'all .2s ease',
                letterSpacing: '0.08em',
              }}
            >
              <span style={{
                width: 14, height: 14, borderRadius: '50%',
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                background: active ? BRAND.cyan : done ? BRAND.cyan : BRAND.line,
                color: active || done ? '#fff' : BRAND.muted,
                fontSize: 9, fontWeight: 700,
              }}>
                {done ? '✓' : i + 1}
              </span>
              {s.toUpperCase()}
            </div>
            {i < steps.length - 1 && (
              <span style={{ color: BRAND.line }}>·</span>
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// MAIN APP
// ─────────────────────────────────────────────────────────────
export default function EyezMarketing() {
  // 'marketing' | 'onboard' | 'payment' | 'done'
  const [view, setView] = useState('marketing');
  const [selectedPlan, setSelectedPlan] = useState(null);
  const [onboardData, setOnboardData] = useState({
    company_name: '',
    company_size: '',
    industry: '',
    full_name: '',
    work_email: '',
    phone: '',
    password: '',
    accept_terms: false,
  });
  // Session token returned by /signup/create. Used to authorise /signup/payment
  const [session, setSession] = useState(null);
  // Once signup completes, we hand the token off to the existing app via localStorage
  // (matches what App.js / Login.js already read).

  // load fonts once
  useEffect(() => {
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = 'https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,500;9..144,600;9..144,700&family=JetBrains+Mono:wght@400;500;600&family=Inter:wght@400;500;600&display=swap';
    document.head.appendChild(link);
    return () => { try { document.head.removeChild(link); } catch (e) {} };
  }, []);

  const startSignup = (planId) => {
    setSelectedPlan(planId);
    setView('onboard');
    window.scrollTo({ top: 0, behavior: 'instant' });
  };

  const goToPayment = (data, sessionFromApi) => {
    setOnboardData(data);
    if (sessionFromApi) setSession(sessionFromApi);
    setView('payment');
    window.scrollTo({ top: 0, behavior: 'instant' });
  };

  const completeSignup = () => {
    // Persist token so the existing /login app picks up the authenticated session.
    if (session && session.access_token) {
      try {
        localStorage.setItem('token', session.access_token);
      } catch (e) { /* private-mode fallback: token sits in memory only */ }
    }
    setView('done');
    window.scrollTo({ top: 0, behavior: 'instant' });
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        fontFamily: '"Inter", -apple-system, BlinkMacSystemFont, sans-serif',
        color: BRAND.ink,
        background: BRAND.paper,
        WebkitFontSmoothing: 'antialiased',
        MozOsxFontSmoothing: 'grayscale',
      }}
    >
      {view === 'marketing' && <Marketing onStart={startSignup} />}
      {view === 'onboard' && (
        <Onboard
          plan={PLANS.find((p) => p.id === selectedPlan)}
          initial={onboardData}
          onBack={() => setView('marketing')}
          onContinue={goToPayment}
        />
      )}
      {view === 'payment' && (
        <Payment
          plan={PLANS.find((p) => p.id === selectedPlan)}
          onboard={onboardData}
          session={session}
          onBack={() => setView('onboard')}
          onComplete={completeSignup}
        />
      )}
      {view === 'done' && <Done onboard={onboardData} plan={PLANS.find((p) => p.id === selectedPlan)} session={session} />}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// MARKETING PAGE
// ─────────────────────────────────────────────────────────────
function Marketing({ onStart }) {
  return (
    <>
      <Nav onSignIn={() => (window.location.href = '/login')} />
      <Hero onStart={() => onStart('growth')} />
      <Marquee />
      <Pillars />
      <HowItWorks />
      <Pricing onSelect={onStart} />
      <Compliance />
      <FAQ />
      <CTAFooter onStart={() => onStart('growth')} />
      <Footer />
    </>
  );
}

function Nav({ onSignIn }) {
  return (
    <nav
      style={{
        position: 'sticky',
        top: 0,
        zIndex: 50,
        backdropFilter: 'saturate(180%) blur(14px)',
        WebkitBackdropFilter: 'saturate(180%) blur(14px)',
        background: 'rgba(250, 251, 252, 0.78)',
        borderBottom: `1px solid ${BRAND.line}`,
      }}
    >
      <div style={{ maxWidth: 1240, margin: '0 auto', padding: '14px 28px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <Wordmark size={32} />
        <div style={{ display: 'flex', alignItems: 'center', gap: 28, fontSize: 14 }}>
          <a href="#how" style={navLink}>How it works</a>
          <a href="#pricing" style={navLink}>Pricing</a>
          <a href="#compliance" style={navLink}>Compliance</a>
          <a href="#faq" style={navLink}>FAQ</a>
          <button onClick={onSignIn} style={{ ...navLink, background: 'none', border: 'none', cursor: 'pointer' }}>Sign in</button>
          <button
            onClick={() => document.getElementById('pricing')?.scrollIntoView({ behavior: 'smooth' })}
            style={{
              background: BRAND.ink,
              color: '#fff',
              border: 'none',
              padding: '10px 18px',
              borderRadius: 999,
              fontSize: 13,
              fontWeight: 500,
              cursor: 'pointer',
              fontFamily: '"JetBrains Mono", monospace',
              letterSpacing: '0.04em',
            }}
          >
            Start free trial →
          </button>
        </div>
      </div>
    </nav>
  );
}

const navLink = {
  color: BRAND.inkSoft,
  textDecoration: 'none',
  fontWeight: 500,
  fontSize: 13,
};

function Hero({ onStart }) {
  return (
    <section style={{ position: 'relative', overflow: 'hidden', paddingTop: 60, paddingBottom: 100 }}>
      {/* background mesh */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: `
            radial-gradient(60% 50% at 80% 10%, rgba(31, 182, 230, 0.15), transparent 60%),
            radial-gradient(40% 40% at 10% 80%, rgba(31, 182, 230, 0.08), transparent 70%)
          `,
          pointerEvents: 'none',
        }}
      />
      {/* hairline grid */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          backgroundImage:
            `linear-gradient(${BRAND.line} 1px, transparent 1px), linear-gradient(90deg, ${BRAND.line} 1px, transparent 1px)`,
          backgroundSize: '64px 64px',
          opacity: 0.4,
          maskImage: 'radial-gradient(60% 50% at 50% 30%, #000, transparent)',
          WebkitMaskImage: 'radial-gradient(60% 50% at 50% 30%, #000, transparent)',
        }}
      />

      <div style={{ position: 'relative', maxWidth: 1240, margin: '0 auto', padding: '0 28px', display: 'grid', gridTemplateColumns: '1.15fr 1fr', gap: 60, alignItems: 'center' }}>
        <div>
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              padding: '6px 12px',
              border: `1px solid ${BRAND.line}`,
              borderRadius: 999,
              background: '#fff',
              fontFamily: '"JetBrains Mono", monospace',
              fontSize: 11,
              letterSpacing: '0.1em',
              color: BRAND.muted,
              marginBottom: 28,
            }}
          >
            <span style={{ width: 6, height: 6, background: BRAND.cyan, borderRadius: '50%', boxShadow: `0 0 12px ${BRAND.cyan}` }} />
            POPIA · NPSA · PASA ALIGNED
          </div>

          <h1
            style={{
              fontFamily: '"Fraunces", Georgia, serif',
              fontSize: 'clamp(48px, 6vw, 84px)',
              fontWeight: 500,
              lineHeight: 0.98,
              letterSpacing: '-0.035em',
              margin: 0,
              color: BRAND.ink,
            }}
          >
            Every mandate.<br />
            <span style={{ fontStyle: 'italic', fontWeight: 400, color: BRAND.cyanDeep }}>Watched</span> for you.
          </h1>

          <p style={{ fontSize: 18, lineHeight: 1.55, color: BRAND.inkSoft, marginTop: 28, maxWidth: 520 }}>
            <strong>eyez ON YOU</strong> verifies South African debit-order mandates, voice and written, against PASA compliance criteria in seconds. Catch the bad mandates before BankservAfrica does.
          </p>

          <div style={{ display: 'flex', gap: 12, marginTop: 36, flexWrap: 'wrap' }}>
            <button
              onClick={onStart}
              style={{
                background: BRAND.ink,
                color: '#fff',
                border: 'none',
                padding: '15px 26px',
                borderRadius: 999,
                fontSize: 14,
                fontWeight: 500,
                cursor: 'pointer',
                fontFamily: '"JetBrains Mono", monospace',
                letterSpacing: '0.04em',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
              }}
            >
              START 14-DAY TRIAL
              <span style={{ display: 'inline-block', width: 6, height: 6, borderRadius: '50%', background: BRAND.cyan, boxShadow: `0 0 8px ${BRAND.cyan}` }} />
            </button>
            <button
              onClick={() => document.getElementById('how')?.scrollIntoView({ behavior: 'smooth' })}
              style={{
                background: 'transparent',
                color: BRAND.ink,
                border: `1px solid ${BRAND.ink}`,
                padding: '14px 26px',
                borderRadius: 999,
                fontSize: 14,
                fontWeight: 500,
                cursor: 'pointer',
                fontFamily: '"JetBrains Mono", monospace',
                letterSpacing: '0.04em',
              }}
            >
              SEE HOW IT WORKS
            </button>
          </div>

          <div style={{ marginTop: 40, display: 'flex', gap: 36, flexWrap: 'wrap', fontSize: 13, color: BRAND.muted }}>
            <Metric value="< 8s" label="avg verification" />
            <Metric value="14" label="compliance checks" />
            <Metric value="99.4%" label="extraction accuracy" />
          </div>
        </div>

        {/* hero visual: big iris with floating verdict cards */}
        <div style={{ position: 'relative', minHeight: 480, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <div style={{ position: 'relative', width: 360, height: 360 }}>
            <IrisMark size={360} animate />
          </div>

          <FloatCard
            style={{ top: 30, right: -10, animationDelay: '0s' }}
            badge="VOICE"
            badgeColor="#16A34A"
            title="COMPLIANT"
            sub="14/14 checks passed · 6.2s"
          />
          <FloatCard
            style={{ bottom: 60, left: -10, animationDelay: '1.2s' }}
            badge="PDF"
            badgeColor="#DC2626"
            title="ID CHECKSUM FAIL"
            sub="9906305123097 · Luhn invalid"
          />
          <FloatCard
            style={{ bottom: -8, right: 40, animationDelay: '2.4s' }}
            badge="AVS"
            badgeColor={BRAND.cyanDeep}
            title="ACCOUNT VERIFIED"
            sub="Capitec · 9876543210"
          />
        </div>
      </div>

      <style>{`
        @keyframes floatIn {
          0% { opacity: 0; transform: translateY(20px); }
          100% { opacity: 1; transform: translateY(0); }
        }
        @keyframes bob {
          0%, 100% { transform: translateY(0); }
          50% { transform: translateY(-6px); }
        }
      `}</style>
    </section>
  );
}

function Metric({ value, label }) {
  return (
    <div>
      <div style={{ fontFamily: '"Fraunces", serif', fontSize: 32, fontWeight: 500, color: BRAND.ink, lineHeight: 1 }}>
        {value}
      </div>
      <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 10, letterSpacing: '0.12em', color: BRAND.muted, marginTop: 4, textTransform: 'uppercase' }}>
        {label}
      </div>
    </div>
  );
}

function FloatCard({ style, badge, badgeColor, title, sub }) {
  return (
    <div
      style={{
        position: 'absolute',
        background: '#fff',
        border: `1px solid ${BRAND.line}`,
        borderRadius: 14,
        padding: '12px 14px',
        boxShadow: '0 20px 50px -20px rgba(11,15,20,0.25), 0 4px 10px -2px rgba(11,15,20,0.06)',
        minWidth: 200,
        animation: 'floatIn .8s ease both, bob 4.2s ease-in-out infinite',
        ...style,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
        <span style={{
          fontFamily: '"JetBrains Mono", monospace',
          fontSize: 9,
          fontWeight: 600,
          letterSpacing: '0.12em',
          padding: '2px 6px',
          borderRadius: 4,
          background: badgeColor + '18',
          color: badgeColor,
        }}>{badge}</span>
        <span style={{ width: 4, height: 4, borderRadius: '50%', background: badgeColor }} />
      </div>
      <div style={{ fontSize: 13, fontWeight: 600, color: BRAND.ink, letterSpacing: '-0.01em' }}>{title}</div>
      <div style={{ fontSize: 11, color: BRAND.muted, marginTop: 2, fontFamily: '"JetBrains Mono", monospace' }}>{sub}</div>
    </div>
  );
}

function Marquee() {
  const items = ['BankservAfrica · PASA', 'POPIA Chapter 3', 'NPSA Code of Conduct', 'Whisper · OpenAI', 'Claude Sonnet · Anthropic', 'AVS · SA ID · CIPC'];
  return (
    <div style={{ borderTop: `1px solid ${BRAND.line}`, borderBottom: `1px solid ${BRAND.line}`, background: '#fff', overflow: 'hidden', padding: '16px 0' }}>
      <div style={{
        display: 'flex',
        gap: 40,
        fontFamily: '"JetBrains Mono", monospace',
        fontSize: 11,
        letterSpacing: '0.16em',
        color: BRAND.muted,
        whiteSpace: 'nowrap',
        animation: 'scroll 30s linear infinite',
      }}>
        {[...items, ...items, ...items].map((t, i) => (
          <span key={i}>· {t.toUpperCase()}</span>
        ))}
      </div>
      <style>{`@keyframes scroll { from { transform: translateX(0); } to { transform: translateX(-50%); } }`}</style>
    </div>
  );
}

function Pillars() {
  const pillars = [
    {
      kicker: '01',
      title: 'Capture',
      body: 'Send a public link or QR code. The debtor authorises by drawn signature, OTP, or voice consent, with AVS, SA ID and CIPC checks inline.',
    },
    {
      kicker: '02',
      title: 'Verify',
      body: 'Drop a voice recording or PDF. We transcribe, extract every field, and grade against your mandate ruleset. Voice and written checklists, side by side.',
    },
    {
      kicker: '03',
      title: 'Defend',
      body: 'Every verdict is a signed, downloadable PDF audit trail. When BankservAfrica disputes a debit, the evidence is one click away.',
    },
  ];
  return (
    <section style={{ padding: '120px 28px', maxWidth: 1240, margin: '0 auto' }}>
      <SectionLabel kicker="THE PRODUCT" title="Three jobs. One iris." />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 28, marginTop: 56 }}>
        {pillars.map((p) => (
          <div
            key={p.kicker}
            style={{
              padding: 32,
              background: '#fff',
              border: `1px solid ${BRAND.line}`,
              borderRadius: 18,
              position: 'relative',
              overflow: 'hidden',
              transition: 'all .3s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.transform = 'translateY(-4px)';
              e.currentTarget.style.boxShadow = '0 20px 40px -20px rgba(11,15,20,0.18)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.transform = 'translateY(0)';
              e.currentTarget.style.boxShadow = 'none';
            }}
          >
            <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 11, letterSpacing: '0.16em', color: BRAND.cyan, marginBottom: 80 }}>
              · {p.kicker}
            </div>
            <h3 style={{ fontFamily: '"Fraunces", serif', fontSize: 38, fontWeight: 500, margin: 0, letterSpacing: '-0.02em', color: BRAND.ink }}>
              {p.title}
            </h3>
            <p style={{ fontSize: 14, lineHeight: 1.6, color: BRAND.inkSoft, marginTop: 16, marginBottom: 0 }}>
              {p.body}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}

function SectionLabel({ kicker, title, center }) {
  return (
    <div style={{ textAlign: center ? 'center' : 'left' }}>
      <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 11, letterSpacing: '0.2em', color: BRAND.cyan }}>
        · {kicker} ·
      </div>
      <h2 style={{
        fontFamily: '"Fraunces", serif',
        fontSize: 'clamp(36px, 4.5vw, 56px)',
        fontWeight: 500,
        letterSpacing: '-0.025em',
        margin: '12px 0 0 0',
        color: BRAND.ink,
        lineHeight: 1.05,
      }}>
        {title}
      </h2>
    </div>
  );
}

function HowItWorks() {
  const steps = [
    { n: '01', t: 'Upload', d: 'Voice recording, PDF, or batch. Web app or API.' },
    { n: '02', t: 'Transcribe', d: 'Whisper transcribes SA English accents. Pdfplumber + Vision for documents.' },
    { n: '03', t: 'Extract', d: 'Claude pulls every required field: name, ID, account, amount, frequency.' },
    { n: '04', t: 'Grade', d: 'Cross-checks against your ruleset and SA banking standards. Luhn, branch codes, fuzzy match.' },
    { n: '05', t: 'Report', d: 'Per-mandate verdict + signed PDF audit trail. Drops into your collections workflow.' },
  ];
  return (
    <section id="how" style={{ background: BRAND.ink, color: '#fff', padding: '120px 28px' }}>
      <div style={{ maxWidth: 1240, margin: '0 auto' }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.6fr', gap: 80, alignItems: 'start' }}>
          <div>
            <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 11, letterSpacing: '0.2em', color: BRAND.cyan }}>
              · HOW IT WORKS ·
            </div>
            <h2 style={{
              fontFamily: '"Fraunces", serif',
              fontSize: 56,
              fontWeight: 500,
              letterSpacing: '-0.025em',
              margin: '12px 0 24px 0',
              lineHeight: 1.02,
            }}>
              Five steps.<br />
              <span style={{ fontStyle: 'italic', color: BRAND.cyan }}>One verdict.</span>
            </h2>
            <p style={{ fontSize: 16, lineHeight: 1.6, color: '#9CA3AF', maxWidth: 380 }}>
              From upload to signed PDF report, the average mandate is verified in under eight seconds. Bulk runs process up to 50 mandates per file.
            </p>
          </div>
          <div>
            {steps.map((s, i) => (
              <div
                key={s.n}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '60px 1fr',
                  gap: 24,
                  padding: '28px 0',
                  borderTop: i === 0 ? `1px solid #2a3340` : 'none',
                  borderBottom: `1px solid #2a3340`,
                  alignItems: 'baseline',
                }}
              >
                <div style={{
                  fontFamily: '"JetBrains Mono", monospace',
                  fontSize: 12,
                  color: BRAND.cyan,
                  letterSpacing: '0.1em',
                }}>{s.n}</div>
                <div>
                  <div style={{
                    fontFamily: '"Fraunces", serif',
                    fontSize: 28,
                    fontWeight: 500,
                    letterSpacing: '-0.02em',
                    marginBottom: 6,
                  }}>{s.t}</div>
                  <div style={{ fontSize: 14, color: '#9CA3AF', lineHeight: 1.6, maxWidth: 540 }}>{s.d}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

function Pricing({ onSelect }) {
  return (
    <section id="pricing" style={{ padding: '120px 28px', maxWidth: 1240, margin: '0 auto' }}>
      <div style={{ textAlign: 'center' }}>
        <SectionLabel kicker="PRICING" title="Bring your own AI keys. Pay only for orchestration." center />
        <p style={{ fontSize: 16, color: BRAND.inkSoft, maxWidth: 620, margin: '20px auto 0' }}>
          You connect your own OpenAI and Anthropic keys. We never see them or charge a markup. eyez bills a flat monthly subscription plus a small per-mandate orchestration fee.
        </p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 20, marginTop: 64 }}>
        {PLANS.map((p) => (
          <PlanCard key={p.id} plan={p} onSelect={() => onSelect(p.id)} />
        ))}
      </div>

      <p style={{ textAlign: 'center', fontSize: 12, color: BRAND.muted, marginTop: 36, fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.06em' }}>
        ALL PRICES EX VAT · BILLED MONTHLY IN ZAR · CANCEL ANY TIME · 14-DAY TRIAL ON ALL PLANS
      </p>
    </section>
  );
}

function PlanCard({ plan, onSelect }) {
  const featured = plan.featured;
  return (
    <div
      style={{
        position: 'relative',
        padding: 32,
        background: featured ? BRAND.ink : '#fff',
        color: featured ? '#fff' : BRAND.ink,
        border: featured ? `1px solid ${BRAND.ink}` : `1px solid ${BRAND.line}`,
        borderRadius: 22,
        display: 'flex',
        flexDirection: 'column',
        transform: featured ? 'translateY(-12px)' : 'none',
        boxShadow: featured ? '0 30px 60px -25px rgba(31,182,230,0.4)' : 'none',
      }}
    >
      {featured && (
        <div style={{
          position: 'absolute',
          top: -12,
          left: '50%',
          transform: 'translateX(-50%)',
          background: BRAND.cyan,
          color: BRAND.ink,
          fontFamily: '"JetBrains Mono", monospace',
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.18em',
          padding: '6px 14px',
          borderRadius: 999,
        }}>
          MOST POPULAR
        </div>
      )}
      <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 11, letterSpacing: '0.16em', color: featured ? BRAND.cyan : BRAND.muted }}>
        · {plan.name.toUpperCase()} ·
      </div>
      <p style={{ fontSize: 13, lineHeight: 1.5, color: featured ? '#A8B2C2' : BRAND.inkSoft, margin: '8px 0 28px 0' }}>
        {plan.tagline}
      </p>

      <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginBottom: 4 }}>
        <span style={{ fontFamily: '"Fraunces", serif', fontSize: 56, fontWeight: 500, letterSpacing: '-0.03em', lineHeight: 1 }}>
          {fmtR(plan.monthly)}
        </span>
        <span style={{ fontSize: 14, color: featured ? '#A8B2C2' : BRAND.muted }}>/month</span>
      </div>
      <div style={{ fontSize: 12, color: featured ? '#A8B2C2' : BRAND.muted, marginBottom: 24 }}>
        + R{plan.perVoice.toFixed(2)}/voice · R{plan.perPdf.toFixed(2)}/PDF orchestration
      </div>

      <button
        onClick={onSelect}
        style={{
          background: featured ? BRAND.cyan : BRAND.ink,
          color: featured ? BRAND.ink : '#fff',
          border: 'none',
          padding: '14px 20px',
          borderRadius: 999,
          fontSize: 13,
          fontWeight: 600,
          fontFamily: '"JetBrains Mono", monospace',
          letterSpacing: '0.04em',
          cursor: 'pointer',
          marginBottom: 28,
        }}
      >
        START WITH {plan.name.toUpperCase()} →
      </button>

      <div style={{ fontSize: 11, fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.1em', color: featured ? '#A8B2C2' : BRAND.muted, marginBottom: 14 }}>
        INCLUDES
      </div>
      <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {plan.highlights.map((h) => (
          <li key={h} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, fontSize: 13.5, lineHeight: 1.5, marginBottom: 10, color: featured ? '#E5E9EF' : BRAND.inkSoft }}>
            <span style={{
              flexShrink: 0,
              marginTop: 6,
              width: 5,
              height: 5,
              background: BRAND.cyan,
              borderRadius: '50%',
            }} />
            {h}
          </li>
        ))}
      </ul>
      <div style={{ marginTop: 'auto', paddingTop: 24, fontSize: 12, color: featured ? '#A8B2C2' : BRAND.muted, fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.04em' }}>
        {plan.seats.toUpperCase()}
      </div>
    </div>
  );
}

function Compliance() {
  return (
    <section id="compliance" style={{ padding: '120px 28px', maxWidth: 1240, margin: '0 auto' }}>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 80, alignItems: 'center' }}>
        <div style={{
          padding: 60,
          background: '#fff',
          border: `1px solid ${BRAND.line}`,
          borderRadius: 24,
          position: 'relative',
          overflow: 'hidden',
        }}>
          <div style={{ position: 'absolute', top: -40, right: -40, opacity: 0.06 }}>
            <IrisMark size={280} />
          </div>
          <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 11, letterSpacing: '0.16em', color: BRAND.cyan, marginBottom: 16 }}>
            · DATA PROTECTION ·
          </div>
          <h3 style={{ fontFamily: '"Fraunces", serif', fontSize: 32, fontWeight: 500, letterSpacing: '-0.025em', margin: '0 0 20px 0', color: BRAND.ink, position: 'relative' }}>
            Your data, your keys, your audit trail.
          </h3>
          <div style={{ display: 'grid', gap: 14, position: 'relative' }}>
            <ComplianceLine label="Encryption at rest" value="Fernet AES-128-CBC + HMAC-SHA256" />
            <ComplianceLine label="API keys" value="Encrypted, never logged, masked in UI" />
            <ComplianceLine label="Audit log" value="Every action · actor · IP · timestamp" />
            <ComplianceLine label="POPIA section" value="Ch. 3 Pt B data subject requests" />
            <ComplianceLine label="MFA" value="TOTP · backup codes · per-user" />
            <ComplianceLine label="Reports retention" value="7 days · auto-deleted" />
          </div>
        </div>

        <div>
          <SectionLabel kicker="COMPLIANCE" title="Built for the auditor, not just the user." />
          <p style={{ fontSize: 16, lineHeight: 1.65, color: BRAND.inkSoft, marginTop: 24 }}>
            eyez is what RegTech ought to be: AI that does the work, with the receipts to prove it. Every verification is timestamped, attributed, and exportable. Switch into BYOK mode and we step out of the AI sub-processor chain entirely. Your customer's data goes from your browser straight to your own OpenAI and Anthropic accounts.
          </p>
          <p style={{ fontSize: 16, lineHeight: 1.65, color: BRAND.inkSoft, marginTop: 16 }}>
            Independent SOC2-style controls. Quarterly access reviews. South African data sovereignty roadmap on the way.
          </p>
        </div>
      </div>
    </section>
  );
}

function ComplianceLine({ label, value }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', paddingBottom: 12, borderBottom: `1px dashed ${BRAND.line}` }}>
      <span style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 11, letterSpacing: '0.08em', color: BRAND.muted, textTransform: 'uppercase' }}>{label}</span>
      <span style={{ fontSize: 13, color: BRAND.ink, fontWeight: 500, textAlign: 'right' }}>{value}</span>
    </div>
  );
}

function FAQ() {
  const items = [
    {
      q: 'What does BYOK mean and why does eyez insist on it?',
      a: 'Bring Your Own Key. You connect your own OpenAI and Anthropic API keys directly into your eyez account, and we encrypt them with Fernet at rest and never log them. AI costs land on your provider invoices, not ours, which keeps eyez out of the data path to those AI sub-processors. It is a stronger POPIA posture for you and a cleaner pricing model for both of us.',
    },
    {
      q: 'How does the 14-day trial work?',
      a: 'You pick a plan, complete onboarding, add a card, and run unlimited verifications for 14 days. We do not charge until day 15 and you can cancel from the admin panel at any time. No mandate quota during trial.',
    },
    {
      q: 'Do you support South African banks specifically?',
      a: 'Yes. We are built for South African mandate compliance: PASA, NPSA, BankservAfrica, Capitec, FNB, Absa, Standard, Nedbank, African Bank, TymeBank. We validate SA ID checksums via Luhn, branch codes against the BankservAfrica list, and run AVS via supported providers.',
    },
    {
      q: 'Can I integrate eyez into my own product?',
      a: 'Yes. Every verification, capture flow, and admin function is available via our REST API. Growth and Enterprise plans include API documentation, SDKs (Python and Node), and integration support.',
    },
    {
      q: 'What happens if my customer disputes a debit?',
      a: 'Every verification produces a signed PDF report with the full extracted field set, compliance verdict, and timestamp. That PDF is the artefact you hand BankservAfrica or your bank when they query a debit. Capture flows additionally produce a separate consent record with IP, user-agent, and capture-time AVS/ID results.',
    },
  ];
  const [open, setOpen] = useState(0);
  return (
    <section id="faq" style={{ padding: '120px 28px', maxWidth: 880, margin: '0 auto' }}>
      <SectionLabel kicker="FAQ" title="Things worth asking." />
      <div style={{ marginTop: 56 }}>
        {items.map((it, i) => (
          <div
            key={i}
            style={{
              borderTop: i === 0 ? `1px solid ${BRAND.line}` : 'none',
              borderBottom: `1px solid ${BRAND.line}`,
            }}
          >
            <button
              onClick={() => setOpen(open === i ? -1 : i)}
              style={{
                width: '100%',
                background: 'none',
                border: 'none',
                padding: '24px 0',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                cursor: 'pointer',
                textAlign: 'left',
                fontFamily: '"Fraunces", serif',
                fontSize: 22,
                fontWeight: 500,
                color: BRAND.ink,
                letterSpacing: '-0.015em',
              }}
            >
              {it.q}
              <span style={{
                fontFamily: '"JetBrains Mono", monospace',
                fontSize: 18,
                color: BRAND.cyan,
                marginLeft: 16,
                transition: 'transform .25s ease',
                transform: open === i ? 'rotate(45deg)' : 'rotate(0)',
              }}>+</span>
            </button>
            {open === i && (
              <div style={{ paddingBottom: 28, fontSize: 15, lineHeight: 1.65, color: BRAND.inkSoft, maxWidth: 720 }}>
                {it.a}
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

function CTAFooter({ onStart }) {
  return (
    <section style={{ padding: '0 28px 120px' }}>
      <div style={{
        maxWidth: 1240,
        margin: '0 auto',
        background: BRAND.ink,
        color: '#fff',
        borderRadius: 28,
        padding: '80px 60px',
        position: 'relative',
        overflow: 'hidden',
      }}>
        <div style={{ position: 'absolute', top: -100, right: -80, opacity: 0.6 }}>
          <IrisMark size={420} animate />
        </div>
        <div style={{ position: 'relative', maxWidth: 600 }}>
          <h2 style={{
            fontFamily: '"Fraunces", serif',
            fontSize: 56,
            fontWeight: 500,
            letterSpacing: '-0.025em',
            margin: 0,
            lineHeight: 1.02,
          }}>
            Stop guessing.<br />
            <span style={{ fontStyle: 'italic', color: BRAND.cyan }}>Start watching.</span>
          </h2>
          <p style={{ fontSize: 18, lineHeight: 1.6, color: '#A8B2C2', marginTop: 24, marginBottom: 36 }}>
            14 days free. Your AI keys, your data, your audit trail. Cancel from the admin panel any time.
          </p>
          <button
            onClick={onStart}
            style={{
              background: BRAND.cyan,
              color: BRAND.ink,
              border: 'none',
              padding: '16px 28px',
              borderRadius: 999,
              fontSize: 14,
              fontWeight: 600,
              cursor: 'pointer',
              fontFamily: '"JetBrains Mono", monospace',
              letterSpacing: '0.04em',
            }}
          >
            START 14-DAY TRIAL →
          </button>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer style={{ background: '#fff', borderTop: `1px solid ${BRAND.line}`, padding: '40px 28px' }}>
      <div style={{ maxWidth: 1240, margin: '0 auto', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 20 }}>
        <Wordmark size={28} />
        <div style={{ display: 'flex', gap: 24, fontSize: 12, fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.08em', color: BRAND.muted }}>
          <span>© 2026 R-TECH (PTY) LTD</span>
          <a href="#" style={{ color: BRAND.muted, textDecoration: 'none' }}>PRIVACY</a>
          <a href="#" style={{ color: BRAND.muted, textDecoration: 'none' }}>TERMS</a>
          <a href="#" style={{ color: BRAND.muted, textDecoration: 'none' }}>SECURITY</a>
        </div>
      </div>
    </footer>
  );
}

// ─────────────────────────────────────────────────────────────
// ONBOARDING
// ─────────────────────────────────────────────────────────────
function Onboard({ plan, initial, onBack, onContinue }) {
  const [step, setStep] = useState(0);
  const [data, setData] = useState(initial);
  const [errors, setErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [serverError, setServerError] = useState(null);

  const update = (patch) => setData((d) => ({ ...d, ...patch }));

  const validateStep = () => {
    const e = {};
    if (step === 0) {
      if (!data.company_name.trim()) e.company_name = 'Required';
      if (!data.industry) e.industry = 'Select one';
      if (!data.company_size) e.company_size = 'Select one';
    }
    if (step === 1) {
      if (!data.full_name.trim()) e.full_name = 'Required';
      if (!data.work_email.trim() || !/^\S+@\S+\.\S+$/.test(data.work_email)) e.work_email = 'Valid work email required';
      if (!data.phone.trim()) e.phone = 'Required';
      if (data.password.length < 8) e.password = 'Min 8 characters';
      if (!data.accept_terms) e.accept_terms = 'Required';
    }
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const next = async () => {
    if (!validateStep()) return;
    setServerError(null);
    if (step < 1) {
      setStep(step + 1);
      return;
    }
    // Final step: create the company + user + trial on the server.
    setSubmitting(true);
    try {
      const session = await api('/signup/create', {
        method: 'POST',
        body: {
          company_name: data.company_name,
          industry: data.industry,
          company_size: data.company_size,
          plan_id: plan.id,
          full_name: data.full_name,
          work_email: data.work_email,
          phone: data.phone,
          password: data.password,
          accept_terms: data.accept_terms,
        },
      });
      onContinue(data, session);
    } catch (e) {
      // Common cases: 400 duplicate email/company → surface to the relevant field
      const msg = e.message || 'Sign-up failed. Please try again.';
      if (/email/i.test(msg)) setErrors((prev) => ({ ...prev, work_email: msg }));
      else if (/company/i.test(msg)) setErrors((prev) => ({ ...prev, company_name: msg }));
      else setServerError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <OnboardShell>
      <OnboardHeader
        plan={plan}
        current={step}
        steps={['Company', 'Account', 'Payment']}
        onBack={step === 0 ? onBack : () => setStep(step - 1)}
        backLabel={step === 0 ? '← Back to plans' : '← Back'}
      />

      <div style={{ marginTop: 56, display: 'grid', gridTemplateColumns: '1fr 380px', gap: 60 }}>
        <div>
          {step === 0 && (
            <StepFrame
              title="Tell us about your company."
              sub="We need a bit of context to set up your tenant. Three quick fields, then your account."
            >
              <Field
                label="Company name"
                error={errors.company_name}
              >
                <input
                  type="text"
                  value={data.company_name}
                  onChange={(e) => update({ company_name: e.target.value })}
                  placeholder="e.g. Your Company (Pty) Ltd"
                  style={inputStyle}
                  autoFocus
                />
              </Field>

              <Field label="Industry" error={errors.industry}>
                <SelectGroup
                  value={data.industry}
                  onChange={(v) => update({ industry: v })}
                  options={[
                    { v: 'collections', l: 'Debt collection' },
                    { v: 'payments', l: 'Payments / TPPP' },
                    { v: 'lending', l: 'Lending / credit' },
                    { v: 'insurance', l: 'Insurance' },
                    { v: 'other', l: 'Other' },
                  ]}
                />
              </Field>

              <Field label="Team size" error={errors.company_size}>
                <SelectGroup
                  value={data.company_size}
                  onChange={(v) => update({ company_size: v })}
                  options={[
                    { v: '1-5', l: '1–5' },
                    { v: '6-20', l: '6–20' },
                    { v: '21-100', l: '21–100' },
                    { v: '100+', l: '100+' },
                  ]}
                />
              </Field>
            </StepFrame>
          )}

          {step === 1 && (
            <StepFrame
              title="Your admin account."
              sub="You'll be the first super-admin. You can invite the rest of your team once you're in."
            >
              <Field label="Full name" error={errors.full_name}>
                <input
                  type="text"
                  value={data.full_name}
                  onChange={(e) => update({ full_name: e.target.value })}
                  placeholder="Jane Doe"
                  style={inputStyle}
                  autoFocus
                />
              </Field>

              <Field label="Work email" error={errors.work_email}>
                <input
                  type="email"
                  value={data.work_email}
                  onChange={(e) => update({ work_email: e.target.value })}
                  placeholder="jane@yourcompany.co.za"
                  style={inputStyle}
                />
              </Field>

              <Field label="Mobile" error={errors.phone}>
                <input
                  type="tel"
                  value={data.phone}
                  onChange={(e) => update({ phone: e.target.value })}
                  placeholder="+27 82 123 4567"
                  style={inputStyle}
                />
              </Field>

              <Field label="Password" error={errors.password} hint="Min 8 characters. You can enable MFA after sign-in.">
                <input
                  type="password"
                  value={data.password}
                  onChange={(e) => update({ password: e.target.value })}
                  placeholder="••••••••"
                  style={inputStyle}
                />
              </Field>

              <label
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 10,
                  padding: '12px 14px',
                  border: `1px solid ${errors.accept_terms ? '#DC2626' : BRAND.line}`,
                  borderRadius: 12,
                  cursor: 'pointer',
                  background: data.accept_terms ? '#F4FAFE' : '#fff',
                  marginTop: 8,
                }}
              >
                <input
                  type="checkbox"
                  checked={data.accept_terms}
                  onChange={(e) => update({ accept_terms: e.target.checked })}
                  style={{ marginTop: 3, width: 16, height: 16, accentColor: BRAND.cyanDeep }}
                />
                <span style={{ fontSize: 13, lineHeight: 1.5, color: BRAND.inkSoft }}>
                  I agree to the <a href="#" style={{ color: BRAND.cyanDeep, fontWeight: 500 }}>Master Service Agreement</a> and acknowledge the <a href="#" style={{ color: BRAND.cyanDeep, fontWeight: 500 }}>POPIA Operator clauses</a>. I confirm I have authority to sign on behalf of my company.
                </span>
              </label>
              {errors.accept_terms && <FieldError msg={errors.accept_terms} />}
            </StepFrame>
          )}

          {serverError && (
            <div style={{
              marginTop: 24, padding: '12px 14px',
              background: '#FEF2F2', border: '1px solid #FECACA',
              borderRadius: 10, color: '#DC2626', fontSize: 13,
              fontFamily: '"JetBrains Mono", monospace',
            }}>
              → {serverError}
            </div>
          )}

          <div style={{ display: 'flex', gap: 10, marginTop: 36 }}>
            <button
              onClick={next}
              disabled={submitting}
              style={{
                background: submitting ? BRAND.muted : BRAND.ink,
                color: '#fff',
                border: 'none',
                padding: '15px 26px',
                borderRadius: 999,
                fontSize: 14,
                fontWeight: 600,
                cursor: submitting ? 'wait' : 'pointer',
                fontFamily: '"JetBrains Mono", monospace',
                letterSpacing: '0.04em',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
              }}
            >
              {submitting ? (<><Spinner /> CREATING ACCOUNT…</>) : (<>CONTINUE →</>)}
            </button>
          </div>
        </div>

        <OrderSummary plan={plan} />
      </div>
    </OnboardShell>
  );
}

function OnboardShell({ children }) {
  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '24px 28px', borderBottom: `1px solid ${BRAND.line}`, background: '#fff' }}>
        <div style={{ maxWidth: 1240, margin: '0 auto' }}>
          <Wordmark size={32} />
        </div>
      </div>
      <div style={{ flex: 1, padding: '60px 28px 120px' }}>
        <div style={{ maxWidth: 1100, margin: '0 auto' }}>
          {children}
        </div>
      </div>
    </div>
  );
}

function OnboardHeader({ plan, current, steps, onBack, backLabel }) {
  return (
    <>
      <button
        onClick={onBack}
        style={{
          background: 'none',
          border: 'none',
          color: BRAND.muted,
          fontFamily: '"JetBrains Mono", monospace',
          fontSize: 11,
          letterSpacing: '0.08em',
          cursor: 'pointer',
          padding: 0,
          marginBottom: 24,
        }}
      >
        {backLabel}
      </button>
      <Stepper current={current} steps={steps} />
    </>
  );
}

function StepFrame({ title, sub, children }) {
  return (
    <>
      <h1 style={{
        fontFamily: '"Fraunces", serif',
        fontSize: 44,
        fontWeight: 500,
        letterSpacing: '-0.025em',
        margin: 0,
        lineHeight: 1.05,
        color: BRAND.ink,
      }}>
        {title}
      </h1>
      <p style={{ fontSize: 15, color: BRAND.inkSoft, lineHeight: 1.6, marginTop: 12, marginBottom: 36, maxWidth: 520 }}>
        {sub}
      </p>
      <div style={{ display: 'grid', gap: 20, maxWidth: 540 }}>
        {children}
      </div>
    </>
  );
}

function Field({ label, error, hint, children }) {
  return (
    <div>
      <label style={{
        display: 'block',
        fontFamily: '"JetBrains Mono", monospace',
        fontSize: 10,
        letterSpacing: '0.14em',
        color: BRAND.muted,
        marginBottom: 8,
        textTransform: 'uppercase',
      }}>
        {label}
      </label>
      {children}
      {hint && !error && <div style={{ fontSize: 11.5, color: BRAND.muted, marginTop: 6 }}>{hint}</div>}
      {error && <FieldError msg={error} />}
    </div>
  );
}

function FieldError({ msg }) {
  return (
    <div style={{
      fontSize: 11.5,
      color: '#DC2626',
      marginTop: 6,
      fontFamily: '"JetBrains Mono", monospace',
      letterSpacing: '0.04em',
    }}>
      → {msg}
    </div>
  );
}

const inputStyle = {
  width: '100%',
  padding: '13px 16px',
  fontSize: 15,
  fontFamily: 'inherit',
  color: BRAND.ink,
  background: '#fff',
  border: `1px solid ${BRAND.line}`,
  borderRadius: 12,
  outline: 'none',
  boxSizing: 'border-box',
  transition: 'border-color .2s ease, box-shadow .2s ease',
};

function SelectGroup({ value, onChange, options }) {
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
      {options.map((o) => {
        const active = value === o.v;
        return (
          <button
            key={o.v}
            type="button"
            onClick={() => onChange(o.v)}
            style={{
              padding: '10px 16px',
              fontSize: 13,
              fontWeight: 500,
              fontFamily: 'inherit',
              background: active ? BRAND.ink : '#fff',
              color: active ? '#fff' : BRAND.inkSoft,
              border: `1px solid ${active ? BRAND.ink : BRAND.line}`,
              borderRadius: 999,
              cursor: 'pointer',
              transition: 'all .15s ease',
            }}
          >
            {o.l}
          </button>
        );
      })}
    </div>
  );
}

function OrderSummary({ plan, includesTrial = true }) {
  if (!plan) return null;
  return (
    <div style={{
      background: '#fff',
      border: `1px solid ${BRAND.line}`,
      borderRadius: 18,
      padding: 24,
      position: 'sticky',
      top: 100,
      alignSelf: 'start',
    }}>
      <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 10, letterSpacing: '0.16em', color: BRAND.cyan, marginBottom: 12 }}>
        · YOUR ORDER ·
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 4 }}>
        <span style={{ fontFamily: '"Fraunces", serif', fontSize: 26, fontWeight: 500, letterSpacing: '-0.02em' }}>
          {plan.name}
        </span>
        <span style={{ fontSize: 13, color: BRAND.muted }}>monthly</span>
      </div>
      <div style={{ fontSize: 13, color: BRAND.inkSoft, marginBottom: 24, lineHeight: 1.5 }}>
        {plan.tagline}
      </div>

      <div style={{ borderTop: `1px dashed ${BRAND.line}`, paddingTop: 16 }}>
        <SummaryRow label="Subscription" value={`${fmtR(plan.monthly)}/mo`} />
        <SummaryRow label="Per voice mandate" value={`R${plan.perVoice.toFixed(2)}`} />
        <SummaryRow label="Per PDF mandate" value={`R${plan.perPdf.toFixed(2)}`} />
        <SummaryRow label="Capture flows" value={plan.perCapture} />
        <SummaryRow label="Seats" value={plan.seats} />
      </div>

      {includesTrial && (
        <div style={{
          marginTop: 20,
          padding: '14px 16px',
          background: '#F4FAFE',
          border: `1px solid #CCE9F5`,
          borderRadius: 12,
          fontSize: 12.5,
          lineHeight: 1.5,
          color: BRAND.inkSoft,
        }}>
          <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 10, fontWeight: 700, letterSpacing: '0.14em', color: BRAND.cyanDeep, marginBottom: 4 }}>
            14-DAY TRIAL
          </div>
          We won't charge your card until day 15. Cancel any time from the admin panel.
        </div>
      )}
    </div>
  );
}

function SummaryRow({ label, value }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', padding: '8px 0' }}>
      <span style={{ fontSize: 12.5, color: BRAND.muted, fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.04em' }}>{label}</span>
      <span style={{ fontSize: 13, color: BRAND.ink, fontWeight: 500 }}>{value}</span>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// PAYMENT
// ─────────────────────────────────────────────────────────────
function Payment({ plan, onboard, session, onBack, onComplete }) {
  const [card, setCard] = useState({
    number: '',
    name: '',
    expiry: '',
    cvc: '',
    save: true,
  });
  const [billing, setBilling] = useState({
    company: onboard.company_name,
    vat: '',
    address: '',
    city: '',
    postcode: '',
    country: 'South Africa',
  });
  const [processing, setProcessing] = useState(false);
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState(null);

  const formatCard = (v) => {
    const digits = v.replace(/\D/g, '').slice(0, 19);
    return digits.replace(/(\d{4})(?=\d)/g, '$1 ');
  };
  const formatExp = (v) => {
    const digits = v.replace(/\D/g, '').slice(0, 4);
    if (digits.length < 3) return digits;
    return digits.slice(0, 2) + ' / ' + digits.slice(2);
  };

  const detectBrand = (num) => {
    const n = num.replace(/\s/g, '');
    if (n.startsWith('4')) return 'VISA';
    if (/^5[1-5]/.test(n) || /^2[2-7]/.test(n)) return 'MASTERCARD';
    if (/^3[47]/.test(n)) return 'AMEX';
    return null;
  };
  const brand = detectBrand(card.number);

  const submit = async () => {
    setServerError(null);
    const e = {};
    const digits = card.number.replace(/\s/g, '');
    if (digits.length < 13) e.number = 'Enter a valid card number';
    if (!card.name.trim()) e.name = 'Cardholder name required';
    if (!/^\d{2}\s\/\s\d{2}$/.test(card.expiry)) e.expiry = 'MM / YY';
    if (card.cvc.length < 3) e.cvc = 'Min 3 digits';
    if (!billing.address.trim()) e.address = 'Required';
    if (!billing.city.trim()) e.city = 'Required';
    if (!billing.postcode.trim()) e.postcode = 'Required';
    setErrors(e);
    if (Object.keys(e).length) return;

    if (!session || !session.access_token) {
      setServerError('Your signup session was lost. Please go back and try again.');
      return;
    }

    const [mm, yy] = card.expiry.split(' / ');

    setProcessing(true);
    try {
      const result = await api('/signup/payment', {
        method: 'POST',
        token: session.access_token,
        body: {
          pan: digits,
          cardholder_name: card.name,
          expiry_mm: mm,
          expiry_yy: yy,
          cvc: card.cvc,
          billing_company: billing.company || null,
          billing_vat: billing.vat || null,
          billing_address: billing.address,
          billing_city: billing.city,
          billing_postcode: billing.postcode,
          billing_country: billing.country,
        },
      });

      if (!result.success) {
        // Processor declined: show specific reason, do not progress.
        setServerError(result.error_message || 'Card was declined. Try another card.');
        setProcessing(false);
        return;
      }
      // Success: move to welcome screen.
      onComplete();
    } catch (err) {
      setServerError(err.message || 'Payment could not be processed. Please try again.');
      setProcessing(false);
    }
  };

  return (
    <OnboardShell>
      <OnboardHeader
        plan={plan}
        current={2}
        steps={['Company', 'Account', 'Payment']}
        onBack={onBack}
        backLabel="← Back to account"
      />

      <div style={{ marginTop: 56, display: 'grid', gridTemplateColumns: '1fr 380px', gap: 60 }}>
        <div>
          <h1 style={{
            fontFamily: '"Fraunces", serif',
            fontSize: 44,
            fontWeight: 500,
            letterSpacing: '-0.025em',
            margin: 0,
            lineHeight: 1.05,
            color: BRAND.ink,
          }}>
            Card on file.
          </h1>
          <p style={{ fontSize: 15, color: BRAND.inkSoft, lineHeight: 1.6, marginTop: 12, marginBottom: 36, maxWidth: 520 }}>
            We authorise R1 today to verify the card and refund it immediately. Your first real charge is on day 15. PCI processing via PayFast / Peach Payments.
          </p>

          {/* card visual */}
          <CardVisual card={card} brand={brand} />

          <div style={{ marginTop: 28, display: 'grid', gap: 18, maxWidth: 540 }}>
            <Field label="Card number" error={errors.number}>
              <div style={{ position: 'relative' }}>
                <input
                  type="text"
                  value={card.number}
                  onChange={(e) => setCard({ ...card, number: formatCard(e.target.value) })}
                  placeholder="4242 4242 4242 4242"
                  style={{ ...inputStyle, fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.04em' }}
                  inputMode="numeric"
                  autoComplete="cc-number"
                />
                {brand && (
                  <span style={{
                    position: 'absolute',
                    right: 14, top: '50%',
                    transform: 'translateY(-50%)',
                    fontFamily: '"JetBrains Mono", monospace',
                    fontSize: 10, fontWeight: 700,
                    letterSpacing: '0.14em',
                    padding: '4px 8px',
                    background: BRAND.ink,
                    color: '#fff',
                    borderRadius: 4,
                  }}>{brand}</span>
                )}
              </div>
            </Field>

            <Field label="Cardholder name" error={errors.name}>
              <input
                type="text"
                value={card.name}
                onChange={(e) => setCard({ ...card, name: e.target.value.toUpperCase() })}
                placeholder="AS ON CARD"
                style={{ ...inputStyle, textTransform: 'uppercase', letterSpacing: '0.05em' }}
                autoComplete="cc-name"
              />
            </Field>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
              <Field label="Expiry" error={errors.expiry}>
                <input
                  type="text"
                  value={card.expiry}
                  onChange={(e) => setCard({ ...card, expiry: formatExp(e.target.value) })}
                  placeholder="MM / YY"
                  style={{ ...inputStyle, fontFamily: '"JetBrains Mono", monospace' }}
                  inputMode="numeric"
                  autoComplete="cc-exp"
                />
              </Field>
              <Field label="CVC" error={errors.cvc}>
                <input
                  type="password"
                  value={card.cvc}
                  onChange={(e) => setCard({ ...card, cvc: e.target.value.replace(/\D/g, '').slice(0, 4) })}
                  placeholder="•••"
                  style={{ ...inputStyle, fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.2em' }}
                  inputMode="numeric"
                  autoComplete="cc-csc"
                />
              </Field>
            </div>
          </div>

          <h2 style={{
            fontFamily: '"Fraunces", serif',
            fontSize: 28,
            fontWeight: 500,
            letterSpacing: '-0.02em',
            marginTop: 48,
            marginBottom: 20,
            color: BRAND.ink,
          }}>
            Billing address.
          </h2>

          <div style={{ display: 'grid', gap: 16, maxWidth: 540 }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
              <Field label="Company name">
                <input
                  type="text"
                  value={billing.company}
                  onChange={(e) => setBilling({ ...billing, company: e.target.value })}
                  style={inputStyle}
                />
              </Field>
              <Field label="VAT number (optional)">
                <input
                  type="text"
                  value={billing.vat}
                  onChange={(e) => setBilling({ ...billing, vat: e.target.value })}
                  placeholder="4123456789"
                  style={inputStyle}
                />
              </Field>
            </div>
            <Field label="Street address" error={errors.address}>
              <input
                type="text"
                value={billing.address}
                onChange={(e) => setBilling({ ...billing, address: e.target.value })}
                placeholder="1 Long Street"
                style={inputStyle}
              />
            </Field>
            <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 14 }}>
              <Field label="City" error={errors.city}>
                <input
                  type="text"
                  value={billing.city}
                  onChange={(e) => setBilling({ ...billing, city: e.target.value })}
                  placeholder="Cape Town"
                  style={inputStyle}
                />
              </Field>
              <Field label="Postcode" error={errors.postcode}>
                <input
                  type="text"
                  value={billing.postcode}
                  onChange={(e) => setBilling({ ...billing, postcode: e.target.value })}
                  placeholder="8001"
                  style={inputStyle}
                />
              </Field>
            </div>
          </div>

          <div style={{
            marginTop: 32,
            padding: '14px 16px',
            background: '#F8FAFC',
            border: `1px solid ${BRAND.line}`,
            borderRadius: 12,
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            fontSize: 12.5,
            color: BRAND.muted,
          }}>
            <LockIcon />
            Card data is tokenised by our PCI-DSS Level 1 processor. eyez never sees the PAN or CVC.
          </div>

          {serverError && (
            <div style={{
              marginTop: 24, padding: '12px 14px',
              background: '#FEF2F2', border: '1px solid #FECACA',
              borderRadius: 10, color: '#DC2626', fontSize: 13,
              fontFamily: '"JetBrains Mono", monospace',
            }}>
              → {serverError}
            </div>
          )}

          <div style={{ display: 'flex', gap: 10, marginTop: 32 }}>
            <button
              onClick={submit}
              disabled={processing}
              style={{
                background: processing ? BRAND.muted : BRAND.ink,
                color: '#fff',
                border: 'none',
                padding: '15px 26px',
                borderRadius: 999,
                fontSize: 14,
                fontWeight: 600,
                cursor: processing ? 'wait' : 'pointer',
                fontFamily: '"JetBrains Mono", monospace',
                letterSpacing: '0.04em',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
              }}
            >
              {processing ? (
                <>
                  <Spinner />
                  AUTHORISING…
                </>
              ) : (
                <>
                  AUTHORISE & START TRIAL
                  <span style={{ width: 6, height: 6, borderRadius: '50%', background: BRAND.cyan }} />
                </>
              )}
            </button>
          </div>
        </div>

        <OrderSummary plan={plan} />
      </div>
    </OnboardShell>
  );
}

function CardVisual({ card, brand }) {
  return (
    <div style={{
      width: '100%',
      maxWidth: 380,
      aspectRatio: '1.586 / 1',
      borderRadius: 18,
      padding: 24,
      background: `linear-gradient(135deg, ${BRAND.ink} 0%, #1A2230 60%, ${BRAND.cyanDeep} 130%)`,
      color: '#fff',
      position: 'relative',
      overflow: 'hidden',
      boxShadow: '0 30px 60px -25px rgba(11,15,20,0.45)',
      fontFamily: '"JetBrains Mono", monospace',
    }}>
      <div style={{ position: 'absolute', top: -40, right: -40, opacity: 0.18 }}>
        <IrisMark size={220} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', position: 'relative' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <IrisMark size={28} />
          <span style={{ fontFamily: '"Fraunces", serif', fontSize: 18, fontWeight: 500, letterSpacing: '-0.01em' }}>eyez</span>
        </div>
        <span style={{ fontSize: 11, letterSpacing: '0.14em', color: BRAND.cyan }}>
          {brand || 'CARD'}
        </span>
      </div>
      <div style={{ position: 'absolute', bottom: 24, left: 24, right: 24 }}>
        <div style={{ fontSize: 18, letterSpacing: '0.12em', marginBottom: 16, minHeight: 22 }}>
          {card.number || '•••• •••• •••• ••••'}
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, letterSpacing: '0.08em', textTransform: 'uppercase', color: '#9CA3AF' }}>
          <div>
            <div style={{ marginBottom: 4 }}>Cardholder</div>
            <div style={{ color: '#fff', fontSize: 12, letterSpacing: '0.05em' }}>{card.name || 'YOUR NAME'}</div>
          </div>
          <div>
            <div style={{ marginBottom: 4 }}>Expires</div>
            <div style={{ color: '#fff', fontSize: 12 }}>{card.expiry || 'MM / YY'}</div>
          </div>
        </div>
      </div>
    </div>
  );
}

function LockIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke={BRAND.muted} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="11" width="18" height="11" rx="2" />
      <path d="M7 11V7a5 5 0 0 1 10 0v4" />
    </svg>
  );
}

function Spinner() {
  return (
    <span style={{
      width: 12, height: 12, borderRadius: '50%',
      border: '2px solid rgba(255,255,255,0.3)',
      borderTopColor: '#fff',
      display: 'inline-block',
      animation: 'spin 0.8s linear infinite',
    }}>
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </span>
  );
}

// ─────────────────────────────────────────────────────────────
// DONE / WELCOME
// ─────────────────────────────────────────────────────────────
function Done({ onboard, plan }) {
  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '24px 28px', borderBottom: `1px solid ${BRAND.line}`, background: '#fff' }}>
        <div style={{ maxWidth: 1240, margin: '0 auto' }}>
          <Wordmark size={32} />
        </div>
      </div>

      <div style={{ flex: 1, padding: '80px 28px', position: 'relative', overflow: 'hidden' }}>
        <div style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', opacity: 0.05, pointerEvents: 'none' }}>
          <IrisMark size={600} animate />
        </div>

        <div style={{ maxWidth: 680, margin: '0 auto', position: 'relative', textAlign: 'center' }}>
          <div style={{ display: 'inline-flex', marginBottom: 32 }}>
            <IrisMark size={88} animate />
          </div>
          <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 11, letterSpacing: '0.2em', color: BRAND.cyan, marginBottom: 16 }}>
            · ACCOUNT CREATED ·
          </div>
          <h1 style={{
            fontFamily: '"Fraunces", serif',
            fontSize: 64,
            fontWeight: 500,
            letterSpacing: '-0.03em',
            margin: 0,
            lineHeight: 1.02,
            color: BRAND.ink,
          }}>
            Welcome to <span style={{ fontStyle: 'italic', color: BRAND.cyanDeep }}>eyez</span>, {onboard.full_name.split(' ')[0] || 'there'}.
          </h1>
          <p style={{ fontSize: 17, color: BRAND.inkSoft, lineHeight: 1.6, marginTop: 24, marginBottom: 0 }}>
            Your <strong>{plan?.name}</strong> tenant for <strong>{onboard.company_name}</strong> is live. We've sent a verification link to <strong style={{ color: BRAND.cyanDeep }}>{onboard.work_email}</strong>. Trial ends in <strong>14 days</strong>.
          </p>

          <div style={{
            marginTop: 40,
            background: '#fff',
            border: `1px solid ${BRAND.line}`,
            borderRadius: 18,
            padding: 28,
            textAlign: 'left',
          }}>
            <div style={{ fontFamily: '"JetBrains Mono", monospace', fontSize: 10, letterSpacing: '0.16em', color: BRAND.muted, marginBottom: 14 }}>
              · NEXT STEPS ·
            </div>
            <NextStep n="1" t="Sign in & verify your email" d="We've emailed you a verification link. Click it to confirm and unlock all features." />
            <NextStep n="2" t="Add your OpenAI & Anthropic keys" d="Go to Account → API Keys. You'll need both before you can run verifications." />
            <NextStep n="3" t="Invite your team" d="Users → Invite. Roles: company admin or verifier." />
            <NextStep n="4" t="Run your first verification" d="Upload a voice recording or PDF mandate. You'll get a verdict in seconds." last />
          </div>

          <div style={{ marginTop: 36, display: 'flex', gap: 12, justifyContent: 'center', flexWrap: 'wrap' }}>
            <button
              onClick={() => (window.location.href = '/login')}
              style={{
                background: BRAND.ink,
                color: '#fff',
                border: 'none',
                padding: '15px 28px',
                borderRadius: 999,
                fontSize: 14,
                fontWeight: 600,
                cursor: 'pointer',
                fontFamily: '"JetBrains Mono", monospace',
                letterSpacing: '0.04em',
              }}
            >
              GO TO DASHBOARD →
            </button>
            <button
              onClick={() => alert('Calendly link would open here')}
              style={{
                background: 'transparent',
                color: BRAND.ink,
                border: `1px solid ${BRAND.ink}`,
                padding: '14px 26px',
                borderRadius: 999,
                fontSize: 14,
                fontWeight: 600,
                cursor: 'pointer',
                fontFamily: '"JetBrains Mono", monospace',
                letterSpacing: '0.04em',
              }}
            >
              BOOK ONBOARDING CALL
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function NextStep({ n, t, d, last }) {
  return (
    <div style={{
      display: 'grid',
      gridTemplateColumns: '32px 1fr',
      gap: 18,
      padding: '16px 0',
      borderBottom: last ? 'none' : `1px solid ${BRAND.line}`,
    }}>
      <div style={{
        width: 28, height: 28,
        borderRadius: '50%',
        background: BRAND.ink,
        color: BRAND.cyan,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontFamily: '"JetBrains Mono", monospace',
        fontSize: 12,
        fontWeight: 700,
      }}>{n}</div>
      <div>
        <div style={{ fontSize: 15, fontWeight: 600, color: BRAND.ink, marginBottom: 4 }}>{t}</div>
        <div style={{ fontSize: 13.5, color: BRAND.inkSoft, lineHeight: 1.5 }}>{d}</div>
      </div>
    </div>
  );
}
