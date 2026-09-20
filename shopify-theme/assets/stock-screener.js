/* ==========================================================================
   Stock screener
   --------------------------------------------------------------------------
   Scores are generated locally from a deterministic hash of the ticker, so a
   given ticker always produces the same scorecard. They are illustrative
   sample scores for demonstrating the tool — they are NOT live market data.
   To wire up real data, replace `buildMetrics()` with a fetch() against your
   own market-data API (Shopify app proxy, or a CORS-enabled endpoint).
   ========================================================================== */
(function () {
  'use strict';

  var STRATEGIES = {
    buy: {
      label: 'Buy Today',
      weights: { cashflow: 0.25, momentum: 0.25, balance: 0.2, dividend: 0.15, profitability: 0.1, valuation: 0.05 },
      multiplier: 1,
      blurb: 'Weighted towards cash generation, momentum and balance-sheet stability for a 0-3 month horizon.'
    },
    long: {
      label: 'Long Term',
      weights: { growth: 0.3, profitability: 0.2, balance: 0.2, valuation: 0.15, cashflow: 0.1, momentum: 0.05 },
      multiplier: 1,
      blurb: 'Weighted towards compounding growth, returns on capital and a sensible entry valuation for 3+ years.'
    },
    risk: {
      label: 'High Risk / Reward',
      weights: { momentum: 0.3, growth: 0.25, valuation: 0.2, balance: 0.15, profitability: 0.05, cashflow: 0.03, dividend: 0.02 },
      multiplier: 1.1,
      blurb: 'Weighted towards momentum and growth potential. Expect high volatility and a wide range of outcomes.'
    }
  };

  var METRIC_LABELS = {
    growth: 'Growth',
    profitability: 'Profitability',
    balance: 'Balance sheet health',
    cashflow: 'Cash flow strength',
    valuation: 'Valuation',
    momentum: 'Momentum',
    dividend: 'Dividend quality'
  };

  /* Deterministic 0-1 pseudo-random from a string seed (xorshift on FNV-1a). */
  function seededValue(seed) {
    var h = 2166136261;
    for (var i = 0; i < seed.length; i++) {
      h ^= seed.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    h ^= h << 13; h >>>= 0;
    h ^= h >> 17;
    h ^= h << 5; h >>>= 0;
    return (h >>> 0) / 4294967295;
  }

  function buildMetrics(ticker) {
    var metrics = {};
    Object.keys(METRIC_LABELS).forEach(function (key) {
      /* 25-99 keeps scores in a plausible band rather than hugging 0. */
      metrics[key] = Math.round(25 + seededValue(ticker.toUpperCase() + ':' + key) * 74);
    });
    return metrics;
  }

  function scoreFor(metrics, strategy) {
    var total = 0;
    Object.keys(strategy.weights).forEach(function (metric) {
      total += (metrics[metric] || 50) * strategy.weights[metric];
    });
    return Math.min(100, Math.round(total * strategy.multiplier));
  }

  function badgeFor(score) {
    if (score >= 80) return 'Excellent';
    if (score >= 60) return 'Good';
    if (score >= 40) return 'Average';
    return 'Weak';
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function Screener(root) {
    this.root = root;
    this.brokerUrl = root.dataset.brokerUrl || 'https://www.hl.co.uk/shares/stock-research/';
    this.brokerName = root.dataset.brokerName || 'Hargreaves Lansdown';
    this.minScore = parseInt(root.dataset.minScore, 10) || 0;
    this.maxResults = parseInt(root.dataset.maxResults, 10) || 5;
    this.storageKey = 'screener:' + (root.dataset.sectionId || 'default');
    this.defaults = (root.dataset.defaultTickers || '')
      .split(',').map(function (t) { return t.trim().toUpperCase(); }).filter(Boolean);

    this.input = root.querySelector('[data-screener-input]');
    this.chips = root.querySelector('[data-screener-tickers]');
    this.error = root.querySelector('[data-screener-error]');
    this.timestamp = root.querySelector('[data-screener-timestamp]');
    this.modal = root.querySelector('[data-screener-modal]');

    this.tickers = this.load();
    this.analysis = {};

    this.bind();
    this.render();
  }

  Screener.prototype.load = function () {
    try {
      var stored = window.localStorage.getItem(this.storageKey);
      if (stored) {
        var parsed = JSON.parse(stored);
        if (Array.isArray(parsed) && parsed.length) return parsed;
      }
    } catch (e) { /* storage unavailable — fall back to defaults */ }
    return this.defaults.slice();
  };

  Screener.prototype.save = function () {
    try {
      window.localStorage.setItem(this.storageKey, JSON.stringify(this.tickers));
    } catch (e) { /* non-fatal */ }
  };

  Screener.prototype.bind = function () {
    var self = this;

    this.root.addEventListener('submit', function (event) {
      if (event.target.matches('[data-screener-form]')) {
        event.preventDefault();
        self.add();
      }
    });

    this.root.addEventListener('click', function (event) {
      var reset = event.target.closest('[data-screener-reset]');
      if (reset) {
        self.tickers = self.defaults.slice();
        self.save();
        self.render();
        return;
      }

      var remove = event.target.closest('[data-screener-remove]');
      if (remove) {
        self.tickers = self.tickers.filter(function (t) { return t !== remove.dataset.screenerRemove; });
        self.save();
        self.render();
        return;
      }

      var details = event.target.closest('[data-screener-details]');
      if (details) {
        self.openModal(details.dataset.ticker, details.dataset.strategy);
        return;
      }

      if (event.target.closest('[data-screener-close]') || event.target === self.modal) {
        self.closeModal();
      }
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') self.closeModal();
    });
  };

  Screener.prototype.setError = function (message) {
    if (this.error) this.error.textContent = message || '';
  };

  Screener.prototype.add = function () {
    var value = (this.input.value || '').trim().toUpperCase();
    if (!value) return;
    if (!/^[A-Z0-9][A-Z0-9.\-]{0,11}$/.test(value)) {
      this.setError('Enter a valid ticker, for example AZN.L or HSBA.L.');
      return;
    }
    if (this.tickers.indexOf(value) !== -1) {
      this.setError(value + ' is already on your list.');
      return;
    }
    this.setError('');
    this.tickers.push(value);
    this.input.value = '';
    this.save();
    this.render();
  };

  Screener.prototype.render = function () {
    var self = this;
    this.analysis = {};

    this.tickers.forEach(function (ticker) {
      var metrics = buildMetrics(ticker);
      self.analysis[ticker] = {
        metrics: metrics,
        scores: {
          buy: scoreFor(metrics, STRATEGIES.buy),
          long: scoreFor(metrics, STRATEGIES.long),
          risk: scoreFor(metrics, STRATEGIES.risk)
        }
      };
    });

    this.renderChips();

    Object.keys(STRATEGIES).forEach(function (key) {
      var list = self.root.querySelector('[data-screener-list="' + key + '"]');
      if (!list) return;

      var ranked = self.tickers
        .map(function (ticker) { return { ticker: ticker, score: self.analysis[ticker].scores[key] }; })
        .filter(function (row) { return row.score >= self.minScore; })
        .sort(function (a, b) { return b.score - a.score; })
        .slice(0, self.maxResults);

      if (!ranked.length) {
        list.innerHTML = '<p class="screener__empty">No tickers currently meet the threshold for this strategy. Add more tickers above.</p>';
        return;
      }

      list.innerHTML = ranked.map(function (row) {
        return self.stockItem(row.ticker, row.score, key);
      }).join('');
    });

    if (this.timestamp) {
      this.timestamp.textContent = 'Last updated ' + new Date().toLocaleString();
    }
  };

  Screener.prototype.renderChips = function () {
    if (!this.chips) return;
    this.chips.innerHTML = this.tickers.map(function (ticker) {
      return '<span class="ticker-chip">' + escapeHtml(ticker) +
        '<button type="button" data-screener-remove="' + escapeHtml(ticker) +
        '" aria-label="Remove ' + escapeHtml(ticker) + '">&times;</button></span>';
    }).join('');
  };

  Screener.prototype.brokerLink = function (ticker) {
    return this.brokerUrl + encodeURIComponent(ticker);
  };

  Screener.prototype.stockItem = function (ticker, score, strategyKey) {
    return '' +
      '<div class="stock-item">' +
        '<div>' +
          '<div class="stock-item__ticker">' + escapeHtml(ticker) + '</div>' +
          '<div class="stock-item__score">' + score + '/100' +
            '<span class="score-badge">' + badgeFor(score) + '</span>' +
          '</div>' +
        '</div>' +
        '<div class="stock-item__actions">' +
          '<button type="button" class="btn btn--secondary btn--small" data-screener-details data-ticker="' +
            escapeHtml(ticker) + '" data-strategy="' + strategyKey + '">Details</button>' +
          '<a class="btn btn--accent btn--small" href="' + escapeHtml(this.brokerLink(ticker)) +
            '" target="_blank" rel="noopener nofollow">Research</a>' +
        '</div>' +
      '</div>';
  };

  Screener.prototype.openModal = function (ticker, strategyKey) {
    if (!this.modal) return;
    var entry = this.analysis[ticker];
    var strategy = STRATEGIES[strategyKey];
    if (!entry || !strategy) return;

    var score = entry.scores[strategyKey];
    var rows = Object.keys(METRIC_LABELS).map(function (metric) {
      return '<div class="metric-row"><span>' + METRIC_LABELS[metric] + '</span><span>' +
        entry.metrics[metric] + '/100</span></div>';
    }).join('');

    this.modal.querySelector('[data-screener-modal-body]').innerHTML = '' +
      '<div class="modal__section">' +
        '<p class="eyebrow">' + escapeHtml(strategy.label) + '</p>' +
        '<h3>' + escapeHtml(ticker) + ' &mdash; ' + score + '/100 (' + badgeFor(score) + ')</h3>' +
        '<p>' + strategy.blurb + '</p>' +
      '</div>' +
      '<div class="modal__section">' +
        '<h3>Metric breakdown</h3>' + rows +
      '</div>' +
      '<div class="modal__section">' +
        '<p><strong>How to read this:</strong> each metric is scored 0-100 and weighted by strategy, ' +
        'so the same company can rank highly for long-term growth and poorly for a short-term trade.</p>' +
      '</div>' +
      '<a class="btn btn--accent btn--full" href="' + escapeHtml(this.brokerLink(ticker)) +
        '" target="_blank" rel="noopener nofollow">Research ' + escapeHtml(ticker) + ' on ' +
        escapeHtml(this.brokerName) + '</a>';

    this.modal.classList.add('is-open');
  };

  Screener.prototype.closeModal = function () {
    if (this.modal) this.modal.classList.remove('is-open');
  };

  function init() {
    document.querySelectorAll('[data-screener]').forEach(function (root) {
      if (!root.dataset.screenerReady) {
        root.dataset.screenerReady = 'true';
        new Screener(root);
      }
    });
  }

  document.addEventListener('DOMContentLoaded', init);
  document.addEventListener('shopify:section:load', init);
})();
