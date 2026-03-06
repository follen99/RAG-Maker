CRAWLER_JS_CODE = """
await (async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── 1. INFINITE SCROLL (Freno a mano: max 3 scroll) ─────────────────────
    await new Promise(resolve => {
        if (document.readyState === 'complete') { resolve(); return; }
        window.addEventListener('load', resolve, { once: true });
        setTimeout(resolve, 3000);  // safety cap ridotto
    });

    let lastHeight = 0;
    for (let i = 0; i < 3; i++) { // RIDOTTO DA 15 a 3
        window.scrollTo(0, document.body.scrollHeight);
        await sleep(300);
        const newHeight = document.body.scrollHeight;
        if (newHeight === lastHeight) break;
        lastHeight = newHeight;
    }
    window.scrollTo(0, 0);

    // ── 2. PAGINATED TABLES (Freno a mano: max 5 pagine) ────────────────────
    const paginatedTables = new Set();
    document.querySelectorAll('table.ninja_footable, .dataTables_wrapper table, table.dataTable').forEach(t => paginatedTables.add(t));

    for (const table of paginatedTables) {
        const tbody = table.querySelector('tbody');
        if (!tbody) continue;

        let pageCount = 0;
        // RIDOTTO DA 500 a 5 per evitare loop infiniti su slider/caroselli
        for (let page = 0; page < 5; page++) { 
            let nextBtn = table.querySelector('.paginate_button.next:not(.disabled), .pagination .next:not(.disabled)');
            if (!nextBtn) break;
            
            nextBtn.click();
            await sleep(500);
            pageCount++;
        }
    }

    // ── 3. EXPAND COLLAPSED SECTIONS ────────────────────────────────────────
    const expandSelectors = [
        'button[aria-expanded="false"]',
        '.accordion-button.collapsed',
        '[data-bs-toggle="collapse"]',
        'summary'
    ];

    for (const sel of expandSelectors) {
        document.querySelectorAll(sel).forEach(trigger => {
            try {
                const skipParent = trigger.closest('nav, [id*="cookie"], [id*="chat"]');
                if (skipParent) return;

                if (trigger.tagName === 'SUMMARY') {
                    trigger.parentElement.setAttribute('open', '');
                } else {
                    trigger.click();
                }
            } catch (_) {}
        });
    }
    await sleep(300);

    // ── 4. REMOVE UI NOISE ──────────────────────────────────────────────────
    const noiseSelectors = [
        'nav', 'footer', 'header', 'aside', 'form',
        '[role="navigation"]', '[role="banner"]', '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]', '[id*="chat"]',
        '[class*="share"]', '[class*="social"]'
    ];
    noiseSelectors.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => el.remove());
    });
})();
"""