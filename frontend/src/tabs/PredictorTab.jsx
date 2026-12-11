import { useState } from 'react'
import { api } from '../api'

const DISCLAIMER =
  'AI-generated research framework only. Not a price prediction or recommendation. Actual results will differ. Data is delayed per Polygon Options Starter plan.'

const HORIZONS = [
  ['1m', '1 Month'],
  ['1y', '1 Year'],
  ['3y', '3 Years'],
  ['5y', '5 Years'],
]
const SCENARIOS = [
  ['bull', 'Bull'],
  ['base', 'Base'],
  ['bear', 'Bear'],
]

const styles = {
  wrap: { maxWidth: '980px', margin: '0 auto' },
  title: { fontSize: '20px', fontWeight: 700, marginBottom: '4px' },
  subtitle: { fontSize: '13px', color: '#a0aec0', marginBottom: '16px' },
  disclaimer: {
    background: '#1a202c', border: '1px solid #4a5568', borderRadius: '8px',
    color: '#cbd5e0', fontSize: '12px', lineHeight: 1.5,
    padding: '10px 14px', margin: '16px 0',
  },
  form: { display: 'flex', gap: '10px', flexWrap: 'wrap', marginBottom: '8px' },
  input: {
    background: '#1a202c', border: '1px solid #4a5568', borderRadius: '6px',
    color: '#e2e8f0', fontSize: '15px', padding: '10px 12px',
    textTransform: 'uppercase', width: '180px',
  },
  button: {
    background: '#2b6cb0', border: 'none', borderRadius: '6px', color: '#fff',
    cursor: 'pointer', fontSize: '14px', fontWeight: 600, padding: '10px 18px',
  },
  error: {
    background: '#2d1515', border: '1px solid #742a2a', borderRadius: '8px',
    color: '#feb2b2', fontSize: '13px', padding: '12px 14px', margin: '16px 0',
  },
  card: {
    background: '#171c26', border: '1px solid #2d3748', borderRadius: '10px',
    padding: '16px', marginBottom: '16px',
  },
  cardTitle: { fontSize: '16px', fontWeight: 700, marginBottom: '10px' },
  row: {
    display: 'grid', gridTemplateColumns: '70px 1fr 1fr', gap: '10px',
    fontSize: '14px', padding: '6px 0', borderBottom: '1px solid #232a38',
  },
  muted: { color: '#a0aec0' },
  label: { fontWeight: 600, color: '#cbd5e0' },
  text: { fontSize: '13px', lineHeight: 1.55, color: '#cbd5e0', marginTop: '10px' },
  facts: {
    display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
    gap: '8px 18px', fontSize: '13px',
  },
}

function money(value) {
  if (value === null || value === undefined) return 'Not available'
  return `$${Number(value).toLocaleString(undefined, {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  })}`
}

function bigMoney(value) {
  if (value === null || value === undefined) return 'Not available'
  const abs = Math.abs(value)
  if (abs >= 1e12) return `$${(value / 1e12).toFixed(2)}T`
  if (abs >= 1e9) return `$${(value / 1e9).toFixed(2)}B`
  if (abs >= 1e6) return `$${(value / 1e6).toFixed(2)}M`
  return money(value)
}

function pct(value) {
  if (value === null || value === undefined) return 'Not available'
  const sign = value > 0 ? '+' : ''
  return `${sign}${Number(value).toFixed(1)}%`
}

function plain(value) {
  return value === null || value === undefined || value === ''
    ? 'Not available' : value
}

export default function PredictorTab() {
  const [ticker, setTicker] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const symbol = ticker.trim().toUpperCase()
    if (!symbol || loading) return
    setLoading(true)
    setError('')
    setResult(null)
    try {
      setResult(await api.predictor.run(symbol))
    } catch (err) {
      setError(err.message || 'Predictor is unavailable right now. Try again shortly.')
    } finally {
      setLoading(false)
    }
  }

  const f = result?.fundamentals

  return (
    <div style={styles.wrap}>
      <div style={styles.title}>Predictor</div>
      <div style={styles.subtitle}>
        Scenario research framework by horizon. Separate from TradeIQ
        setups, scores, and position sizing.
      </div>

      <div style={styles.disclaimer}>{DISCLAIMER}</div>

      <form style={styles.form} onSubmit={submit}>
        <input
          style={styles.input}
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
          placeholder="Ticker, e.g. AAPL"
          aria-label="Stock ticker"
          maxLength={10}
        />
        <button style={styles.button} type="submit" disabled={loading}>
          {loading ? 'Building scenarios...' : 'Run Predictor'}
        </button>
      </form>
      {loading && (
        <div style={styles.text}>
          Retrieving delayed market data and building the scenario
          framework. This can take up to a minute.
        </div>
      )}
      {error && <div style={styles.error}>{error}</div>}

      {result && (
        <>
          <div style={styles.card}>
            <div style={styles.cardTitle}>
              {result.ticker}
              {result.company_name ? `, ${result.company_name}` : ''}
              {'  '}{money(result.current_price)}
            </div>
            <div style={styles.muted}>
              Data as of {new Date(result.data_as_of).toLocaleString()}.
              {' '}{result.data_source}.
            </div>
            <div style={{ ...styles.facts, marginTop: '12px' }}>
              <div><span style={styles.label}>Market cap: </span>{bigMoney(f.market_cap)}</div>
              <div><span style={styles.label}>Sector: </span>{plain(f.sector)}</div>
              <div><span style={styles.label}>Industry: </span>{plain(f.industry)}</div>
              <div><span style={styles.label}>Revenue: </span>{bigMoney(f.revenue_ttm)}</div>
              <div><span style={styles.label}>EPS: </span>{plain(f.eps_ttm)}</div>
              <div><span style={styles.label}>P/E: </span>{plain(f.pe_ratio)}</div>
              <div><span style={styles.label}>1 month: </span>{pct(f.performance['1m_pct'])}</div>
              <div><span style={styles.label}>3 months: </span>{pct(f.performance['3m_pct'])}</div>
              <div><span style={styles.label}>1 year: </span>{pct(f.performance['1y_pct'])}</div>
            </div>
          </div>

          {HORIZONS.map(([key, label]) => {
            const horizon = result.horizons[key]
            if (!horizon) return null
            return (
              <div style={styles.card} key={key}>
                <div style={styles.cardTitle}>{label}</div>
                {SCENARIOS.map(([scenario, scenarioLabel]) => {
                  const band = horizon[scenario]
                  return (
                    <div style={styles.row} key={scenario}>
                      <div style={styles.label}>{scenarioLabel}</div>
                      <div>{money(band.low)} to {money(band.high)}</div>
                      <div style={styles.muted}>
                        {pct(band.implied_return_pct.low)} to{' '}
                        {pct(band.implied_return_pct.high)} vs current price
                      </div>
                    </div>
                  )
                })}
                <div style={styles.text}>
                  <span style={styles.label}>Drivers: </span>{horizon.drivers}
                </div>
                <div style={styles.text}>
                  <span style={styles.label}>Assumptions: </span>{horizon.assumptions}
                </div>
                <div style={styles.text}>
                  <span style={styles.label}>Invalidation: </span>{horizon.invalidation}
                </div>
              </div>
            )
          })}

          {result.key_risks?.length > 0 && (
            <div style={styles.card}>
              <div style={styles.cardTitle}>Key Risks</div>
              <ul style={{ ...styles.text, margin: 0, paddingLeft: '18px' }}>
                {result.key_risks.map((risk, i) => <li key={i}>{risk}</li>)}
              </ul>
            </div>
          )}
          {result.data_limitations?.length > 0 && (
            <div style={styles.card}>
              <div style={styles.cardTitle}>Data Limitations</div>
              <ul style={{ ...styles.text, margin: 0, paddingLeft: '18px' }}>
                {result.data_limitations.map((note, i) => <li key={i}>{note}</li>)}
              </ul>
            </div>
          )}

          <div style={styles.disclaimer}>{result.disclaimer || DISCLAIMER}</div>
        </>
      )}
    </div>
  )
}
