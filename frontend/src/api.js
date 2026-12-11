const BASE = import.meta.env.VITE_API_BASE ?? ''

async function request(path, options = {}) {
  const timeoutMs = options.timeoutMs
  const controller = timeoutMs ? new AbortController() : null
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null
  try {
    const res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json', ...options.headers },
      ...options,
      signal: controller ? controller.signal : options.signal,
      body: options.body ? JSON.stringify(options.body) : undefined,
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }))
      const detail = err.detail
      // Named backend errors arrive as {error, reason}; show the reason
      // plainly instead of "[object Object]". A plain string detail
      // still shows as-is.
      const message =
        typeof detail === 'string' ? detail
        : detail && typeof detail === 'object'
          ? (detail.reason || detail.error || JSON.stringify(detail))
          : `HTTP ${res.status}`
      throw new Error(message || `HTTP ${res.status}`)
    }
    return res.json()
  } catch (err) {
    if (err && err.name === 'AbortError') {
      throw new Error('Request timed out, still loading, try again')
    }
    throw err
  } finally {
    if (timer) clearTimeout(timer)
  }
}

export const api = {
  options: {
    getRecommendations: () => request('/api/options/recommendations'),
    refresh: () => request('/api/options/refresh', { method: 'POST' }),
    getDirectional: () => request('/api/options/directional'),
    refreshDirectional: () => request('/api/options/directional/refresh', { method: 'POST' }),
  },
  wheel: {
    getRecommendations: () => request('/api/wheel/recommendations'),
    acceptRecommendation: (id, body) =>
      request(`/api/wheel/recommendations/${id}/accept`, { method: 'POST', body }),
    getPositions: (includeClosed = false) =>
      request(`/api/wheel/positions?include_closed=${includeClosed}`),
    getPosition: (id) => request(`/api/wheel/positions/${id}`),
    updateStatus: (id, body) =>
      request(`/api/wheel/positions/${id}/status`, { method: 'PATCH', body }),
    getCallSuggestion: (id) => request(`/api/wheel/positions/${id}/call-suggestion`),
    refreshCallSuggestion: (id) =>
      request(`/api/wheel/positions/${id}/call-suggestion/refresh`, { method: 'POST' }),
    refresh: () => request('/api/wheel/refresh', { method: 'POST' }),
    customAnalyze: (ticker) =>
      request('/api/wheel/custom-analyze', { method: 'POST', body: { ticker } }),
    exportPositions: () => request('/api/wheel/positions/export'),
    getRollAlert: (id) => request(`/api/wheel/positions/${id}/roll-alert`),
    getRollSuggestion: (id) => request(`/api/wheel/positions/${id}/roll-suggestion`, { method: 'POST' }),
    getScannerCandidates: (mode = 'wheel') => request(`/api/wheel/scanner/candidates?mode=${mode}`),
    refreshScanner: (mode = 'wheel') => request(`/api/wheel/scanner/refresh?mode=${mode}`, { method: 'POST' }),
    getScannerStatus: () => request('/api/wheel/scanner/status'),
  },
  market: {
    getContext: (refresh = false) => request(`/api/market/context${refresh ? '?refresh=true' : ''}`),
  },
  account: {
    getBalance: () => request('/api/account'),
    deposit: (amount, note) => request('/api/account/deposit', { method: 'POST', body: { amount, note } }),
    setBalance: (balance, note) => request('/api/account', { method: 'PATCH', body: { balance, note } }),
    getTransactions: () => request('/api/account/transactions'),
  },
  performance: {
    getSummary: () => request('/api/performance/summary'),
  },
  watchlist: {
    list: () => request('/api/watchlist'),
    add: (ticker, notes = '') => request('/api/watchlist', { method: 'POST', body: { ticker, notes } }),
    bulkAdd: (tickers) => request('/api/watchlist/bulk-add', { method: 'POST', body: { tickers } }),
    remove: (ticker) => request(`/api/watchlist/${ticker}`, { method: 'DELETE' }),
    score: (ticker) => request(`/api/watchlist/${ticker}/score`, { method: 'POST' }),
    quickScore: (ticker) => request(`/api/watchlist/${ticker}/quick-score`, { method: 'POST' }),
  },
  today: {
    get: (explainClaude = false) =>
      request(`/api/today${explainClaude ? '?explain=claude' : ''}`),
    getSettings: () => request('/api/today/settings'),
    saveSettings: (body) =>
      request('/api/today/settings', { method: 'PUT', body }),
  },
  aiPicks: {
    latest: () => request('/api/ai-picks/latest'),
    generate: (tickers) =>
      request('/api/ai-picks/generate', { method: 'POST', body: { tickers } }),
  },
  book: {
    scoreboard: () => request('/api/book/scoreboard'),
    incomeCalendar: () => request('/api/book/income-calendar'),
  },
  champions: {
    get: () => request('/api/champions'),
    refresh: () => request('/api/champions/refresh', { method: 'POST' }),
    stats: () => request('/api/champions/stats'),
    outcomeJob: () => request('/api/champions/outcome-job', { method: 'POST' }),
  },
  coveredCalls: {
    analyze: (ticker, costBasis = null) =>
      request('/api/covered-calls/analyze', {
        method: 'POST',
        body: { ticker, cost_basis: costBasis },
      }),
    weeklyAnalyze: (ticker, costBasis = null) =>
      request('/api/covered-calls/weekly-analyze', {
        method: 'POST',
        body: { ticker, cost_basis: costBasis },
      }),
  },
  scanner: {
    scan: () => request('/api/scanner/scan'),
    marketStatus: () => request('/api/scanner/market-status'),
  },
  flow: {
    scan: () => request('/api/flow/scan'),
  },
  alerts: {
    getToday: () => request('/api/alerts/today'),
    getRegistry: () => request('/api/alerts/registry'),
    getStats: () => request('/api/alerts/stats'),
    getJournal: (setupKey) => request(`/api/alerts/journal${setupKey ? `?setup_key=${setupKey}` : ''}`),
    setStatus: (key, status) => request(`/api/alerts/registry/${key}/status`, { method: 'POST', body: { status } }),
    triggerRun: () => request('/api/alerts/run', { method: 'POST' }),
    triggerOutcomeJob: () => request('/api/alerts/outcome-job', { method: 'POST' }),
  },
  getStatus: () => request('/api/status'),
  discovery: {
    get: () => request('/api/discovery'),
    scan: () => request('/api/discovery/scan', { method: 'POST' }),
  },
  dcf: {
    get: (ticker) => request(`/api/dcf/${encodeURIComponent(ticker)}`),
  },
  cef: {
    scan: () => request('/api/cef/scan'),
    refresh: () => request('/api/cef/refresh', { method: 'POST' }),
  },
  dividendPath: {
    recommend: (startCap = 61000, weeklyDca = 500) =>
      request(`/api/dividend-path/recommend?starting_capital=${startCap}&weekly_dca=${weeklyDca}`),
    project: (startCap = 61000, monthly = 500) =>
      request(`/api/dividend-path/project?starting_capital=${startCap}&monthly_contribution=${monthly}`),
    refresh: (startCap = 61000, weeklyDca = 500) =>
      request(`/api/dividend-path/refresh?starting_capital=${startCap}&weekly_dca=${weeklyDca}`, { method: 'POST' }),
  },
  twelveStep: {
    getData: (ticker) => request(`/api/twelve-step/data/${encodeURIComponent(ticker)}`),
    screener: (filters) => request('/api/twelve-step/screener', { method: 'POST', body: filters }),
  },
  coveredCallPicks: {
    get: (ticker, { expiry, shares, costBasis } = {}) => {
      const params = new URLSearchParams()
      if (expiry) params.set('expiry', expiry)
      if (shares !== undefined && shares !== null && shares !== '') params.set('shares', shares)
      if (costBasis !== undefined && costBasis !== null && costBasis !== '') params.set('cost_basis', costBasis)
      const query = params.toString()
      return request(`/api/covered-call-picks/${encodeURIComponent(ticker)}${query ? `?${query}` : ''}`)
    },
  },
  lookup: {
    get: (ticker, explain = false) =>
      request(`/api/lookup/${encodeURIComponent(ticker)}${explain ? '?explain=true' : ''}`),
    getOndemand: (ticker) =>
      request(`/api/lookup/${encodeURIComponent(ticker)}/ondemand`),
    alignOndemand: (ticker, body) =>
      request(`/api/lookup/${encodeURIComponent(ticker)}/ondemand/align`, { method: 'POST', body }),
  },
  story: {
    get: (ticker) =>
      request(`/api/story/${encodeURIComponent(ticker)}`),
  },
  topStocks: {
    // Grading 20 tickers takes over a minute cold, so allow 90s
    // before the request aborts with a plain timeout message.
    get: () => request('/api/top-stocks', { timeoutMs: 90000 }),
  },
  search: {
    companies: (q) =>
      request(`/api/search?q=${encodeURIComponent(q)}`, { timeoutMs: 10000 }),
  },
  predictor: {
    // A Claude scenario call can take a while, allow 120s.
    run: (ticker) =>
      request('/api/predictor', {
        method: 'POST', body: { ticker }, timeoutMs: 120000,
      }),
  },
  recommendation: {
    get: (ticker) =>
      request(`/api/recommendation/${encodeURIComponent(ticker)}`),
  },
  challenge: {
    getState: () => request('/api/challenge'),
    initAccount: (body) => request('/api/challenge/account', { method: 'POST', body }),
    addCashFlow: (body) => request('/api/challenge/cash-flows', { method: 'POST', body }),
    addTrade: (body) => request('/api/challenge/trades', { method: 'POST', body }),
    updateMark: (id, current_price) =>
      request(`/api/challenge/trades/${id}/mark`, { method: 'PATCH', body: { current_price } }),
    closeTrade: (id, body) =>
      request(`/api/challenge/trades/${id}/close`, { method: 'POST', body }),
    snapshot: () => request('/api/challenge/snapshot', { method: 'POST' }),
    refreshAlerts: () => request('/api/challenge/alerts/refresh', { method: 'POST' }),
    testAlert: () => request('/api/challenge/alerts/test', { method: 'POST' }),
    setAlertStatus: (id, status) =>
      request(`/api/challenge/alerts/${id}`, { method: 'PATCH', body: { status } }),
  },
}
