/* Local Polymarket minimal frontend */

const api = {
  token: localStorage.getItem('lp_token') || null,
  setToken(t) {
    this.token = t; if (t) localStorage.setItem('lp_token', t); else localStorage.removeItem('lp_token');
    updateAuthUI();
  },
  headers() {
    const h = { 'Content-Type': 'application/json' };
    if (this.token) h['Authorization'] = 'Bearer ' + this.token;
    return h;
  },
  async get(path) {
    const res = await fetch(path, { headers: this.headers() });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  async post(path, body) {
    const res = await fetch(path, { method: 'POST', headers: this.headers(), body: JSON.stringify(body||{}) });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }
};

const el = (id) => document.getElementById(id);

function setText(id, text) { el(id).textContent = text; }

function toUtcIsoFromLocalInput(val) {
  if (!val) return null;
  const d = new Date(val);
  if (isNaN(d.getTime())) return null;
  return d.toISOString();
}

async function register() {
  const username = el('username').value.trim();
  const pin = el('pin').value.trim();
  el('authMsg').textContent = '';
  try {
    const data = await api.post('/api/auth/register', { username, pin });
    api.setToken(data.token);
    await refreshMe();
  } catch (e) {
    el('authMsg').textContent = 'Register error: ' + (e.message || e);
  }
}

async function login() {
  const username = el('username').value.trim();
  const pin = el('pin').value.trim();
  el('authMsg').textContent = '';
  try {
    const data = await api.post('/api/auth/login', { username, pin });
    api.setToken(data.token);
    await refreshMe();
  } catch (e) {
    el('authMsg').textContent = 'Login error: ' + (e.message || e);
  }
}

function logout() { api.setToken(null); updateAuthUI(); }

function updateAuthUI() {
  const who = el('whoami');
  const logoutBtn = el('logoutBtn');
  if (api.token) { who.textContent = 'Logged in'; logoutBtn.style.display = ''; }
  else { who.textContent = 'Not logged in'; logoutBtn.style.display = 'none'; }
}

async function refreshMe() {
  try {
    if (!api.token) { 
      setText('balance', '-'); 
      setText('role', '-'); 
      el('adminCard').style.display = 'none'; 
      return; 
    }
    const data = await api.get('/api/me');
    const u = data.user;
    setText('whoami', 'User: ' + u.username);
    setText('balance', String(u.balance));
    setText('role', u.is_admin ? 'admin' : 'user');
    // Show Betting Central to all users
    el('adminCard').style.display = 'block';
  } catch (e) {
    console.warn('me error', e);
  }
}

async function createMarket() {
  const title = el('m_title').value.trim();
  const description = el('m_desc').value.trim();
  const outcomes = el('m_outcomes').value.split(',').map(s=>s.trim()).filter(Boolean);
  const close_at = toUtcIsoFromLocalInput(el('m_close').value);
  el('createMsg').textContent = '';
  try {
    await api.post('/api/markets', { title, description, outcomes, close_at });
    el('createMsg').textContent = 'Created!';
    el('m_title').value = '';
    el('m_desc').value = '';
    el('m_outcomes').value = '';
    el('m_close').value = '';
    await refreshMarkets();
  } catch (e) {
    el('createMsg').textContent = 'Error: ' + (e.message || e);
  }
}

function marketCard(m) {
  const pools = m.pools || {};
  const poolList = m.outcomes.map(o => `${o}: ${pools[o]||0}`).join(' | ');
  const status = m.status + (m.close_at ? ` (closes ${m.close_at})` : '');

  const betOutcomeSelect = `<select class="form-select form-select-sm" data-outcome>
    ${m.outcomes.map(o=>`<option value="${o}">${o}</option>`).join('')}
  </select>`;

  // Format bets if they exist
  const betsHtml = m.bets && m.bets.length > 0 
    ? `<div class="mt-3">
         <h6>Bets:</h6>
         <ul class="list-group list-group-flush small">
           ${m.bets.map(bet => 
             `<li class="list-group-item d-flex justify-content-between align-items-center">
                <span>${bet.outcome}: ${bet.amount} (${new Date(bet.placed_at).toLocaleString()})</span>
                <span class="badge bg-secondary">User: ${bet.username || bet.user_id.substring(0, 8)}</span>
              </li>`
           ).join('')}
         </ul>
       </div>`
    : '<div class="text-muted small mt-2">No bets placed yet</div>';

  // Add username to bets if not already present
  if (m.bets && m.bets.length > 0) {
    // We'll need to fetch usernames from the backend or have them included in the market data
    // For now, we'll just show the user ID if username is not available
  }

  return `
  <div class="card shadow-sm mb-3">
    <div class="card-body">
      <div class="d-flex justify-content-between">
        <h6 class="card-title">#${m.id} ${m.title}</h6>
        <span class="badge bg-${m.status==='resolved'?'success':m.status==='closed'?'secondary':'info'}">${m.status}</span>
      </div>
      <p class="card-text">${m.description||''}</p>
      <div class="small text-muted">Pools — ${poolList}</div>
      ${betsHtml}
      <div class="mt-2 d-flex flex-wrap gap-2 align-items-end">
        <div style="min-width:150px;">${betOutcomeSelect}</div>
        <input type="number" min="1" class="form-control form-control-sm" placeholder="Amount" data-amount style="width:120px;" />
        <button class="btn btn-sm btn-primary" data-action="bet">Bet</button>
        <div class="vr"></div>
        ${m.outcomes.map(o=>`<button class="btn btn-sm btn-outline-success" data-action="vote" data-value="${o}">Vote ${o}</button>`).join(' ')}
        <button class="btn btn-sm btn-outline-secondary" data-action="resolveByVotes">Resolve by votes</button>
      </div>
      <div class="small mt-2" data-msg></div>
    </div>
  </div>`;
}

async function refreshMarkets() {
  const container = el('markets');
  if (!container) {
    console.error('Markets container not found');
    return;
  }
  
  container.innerHTML = '<div class="text-muted">Loading markets...</div>';
  
  try {
    const data = await api.get('/api/markets');
    const markets = data.markets || [];
    
    if (markets.length > 0) {
      container.innerHTML = markets.map(marketCard).join('');
    } else {
      container.innerHTML = '<div class="text-muted">No markets yet</div>';
    }
  } catch (e) {
    console.error('Error loading markets:', e);
    container.innerHTML = `
      <div class="alert alert-danger">
        <strong>Error loading markets:</strong> ${e.message}
        <button class="btn btn-sm btn-outline-secondary ms-2" onclick="refreshMarkets()">Retry</button>
      </div>`;
  }
}

// Refresh Betting Central data
async function refreshBettingCentral() {
  const token = localStorage.getItem('lp_token');
  if (!token) return;

  try {
    const response = await fetch('/api/betting-central', {
      headers: { 'Authorization': `Bearer ${token}` }
    });
    
    if (!response.ok) throw new Error('Failed to fetch betting central data');
    
    const data = await response.json();
    
    // Update summary data
    document.getElementById('totalBets').textContent = data.total_bets || 0;
    document.getElementById('totalCollected').textContent = data.total_collected || 0;
    const collectionRate = data.collection_percentage ? data.collection_percentage.toFixed(1) : 0;
    document.getElementById('collectionRate').textContent = `${collectionRate}%`;
    
    // Update user collection data
    const userCollectionData = document.getElementById('userCollectionData');
    userCollectionData.innerHTML = '';
    
    // Check if we have user data
    if (data.user_bets && typeof data.user_bets === 'object') {
      for (const [username, bets] of Object.entries(data.user_bets)) {
        const collected = data.user_collections?.[username] || 0;
        const percentage = data.collection_percentages?.[username] || 0;
        
        const userDiv = document.createElement('div');
        userDiv.className = 'mb-2';
        userDiv.innerHTML = `
          <strong>${username}</strong>: ${bets} bet, ${collected} collected (${percentage.toFixed(1)}%)
        `;
        userCollectionData.appendChild(userDiv);
      }
    }
    
    // Update market bet data
    const marketBetData = document.getElementById('marketBetData');
    if (marketBetData) {
      marketBetData.innerHTML = '';
      
      if (data.markets && Array.isArray(data.markets)) {
        data.markets.forEach(market => {
          const marketDiv = document.createElement('div');
          marketDiv.className = 'mb-3';
          
          let marketHtml = `
            <div class="card mb-2">
              <div class="card-header">
                ${market.title} ${market.resolved ? '(Resolved)' : ''}
              </div>
              <div class="card-body">
                <table class="table table-sm">
                  <thead>
                    <tr>
                      <th>User</th>
                      <th>Outcome</th>
                      <th>Amount</th>
                      <th>When</th>
                    </tr>
                  </thead>
                  <tbody>
          `;
          
          // Add each bet as a row
          if (market.bets && Array.isArray(market.bets)) {
            market.bets.forEach(bet => {
              marketHtml += `
                <tr>
                  <td>${bet.user || 'Unknown'}</td>
                  <td>${bet.outcome || 'N/A'}</td>
                  <td>${bet.amount || 0}</td>
                  <td>${bet.timestamp ? new Date(bet.timestamp).toLocaleString() : 'N/A'}</td>
                </tr>
              `;
            });
          } else {
            marketHtml += '<tr><td colspan="4">No bets placed yet</td></tr>';
          }
          
          marketHtml += `
                  </tbody>
                </table>
              </div>
            </div>
          `;
          
          marketDiv.innerHTML = marketHtml;
          marketBetData.appendChild(marketDiv);
        });
      } else {
        marketBetData.innerHTML = '<div class="text-muted">No market data available</div>';
      }
    }
  } catch (error) {
    console.error('Error refreshing betting central:', error);
    alert('Failed to refresh betting central data: ' + error.message);
  }
}

// Old admin summary function removed - replaced with Betting Central

// Initialize the application when the DOM is fully loaded
function initializeApp() {
  // Set up event listeners
  const registerBtn = el('registerBtn');
  const loginBtn = el('loginBtn');
  const logoutBtn = el('logoutBtn');
  const createMarketBtn = el('createMarketBtn');
  const refreshMarketsBtn = el('refreshMarketsBtn');
  const refreshSummaryBtn = document.getElementById('refreshSummary');
  
  if (registerBtn) registerBtn.addEventListener('click', register);
  if (loginBtn) loginBtn.addEventListener('click', login);
  if (logoutBtn) logoutBtn.addEventListener('click', logout);
  if (createMarketBtn) createMarketBtn.addEventListener('click', createMarket);
  if (refreshMarketsBtn) refreshMarketsBtn.addEventListener('click', refreshMarkets);
  if (refreshSummaryBtn) refreshSummaryBtn.addEventListener('click', refreshBettingCentral);

  // Initialize app state and load data
  async function loadApp() {
    // Add a small delay to ensure DOM is fully ready
    await new Promise(resolve => setTimeout(resolve, 100));
    
    const token = localStorage.getItem('lp_token');
    if (token) {
      try {
        api.setToken(token);
        await api.get('/api/me');
        
        const authEl = el('auth');
        const appEl = el('app');
        const adminCardEl = el('adminCard');
        
        if (authEl) authEl.style.display = 'none';
        if (appEl) appEl.style.display = 'block';
        
        // Load initial data
        await Promise.all([
          refreshMe(),
          refreshMarkets(),
          refreshBettingCentral()
        ]);
        
        // Show Betting Central to all users
        if (adminCardEl) adminCardEl.style.display = 'block';
      } catch (e) {
        console.warn('Stored token invalid, clearing', e);
        localStorage.removeItem('lp_token');
        const authEl = el('auth');
        const appEl = el('app');
        if (authEl) authEl.style.display = 'block';
        if (appEl) appEl.style.display = 'none';
      }
    } else {
      const authEl = el('auth');
      const appEl = el('app');
      if (authEl) authEl.style.display = 'block';
      if (appEl) appEl.style.display = 'none';
    }
  }

  // Start loading the app
  loadApp();

  // Set up auto-refresh for Betting Central
  setInterval(() => {
    if (api.token) refreshBettingCentral();
  }, 30000);
}

// Start the app when DOM is ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initializeApp);
} else {
  // DOM is already ready
  initializeApp();
}
