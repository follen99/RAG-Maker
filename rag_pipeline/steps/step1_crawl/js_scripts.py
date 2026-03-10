"""
steps/step1_crawl/js_scripts.py

Script JS iniettato da crawl4ai in ogni pagina prima della cattura.
Obiettivo: massimizzare il contenuto visibile espandendo menu, accordion,
tab, lazy-load, infinite scroll, ecc., rimanendo il più veloce possibile.
"""

CRAWLER_JS_CODE = """
await (async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── 0. ATTENDI IL DOM ────────────────────────────────────────────────────
    await new Promise(resolve => {
        if (document.readyState === 'complete') { resolve(); return; }
        window.addEventListener('load', resolve, { once: true });
        setTimeout(resolve, 4000);
    });

    // ── 1. INFINITE SCROLL (max 5 scroll, early-exit se altezza stabile) ────
    let lastHeight = 0;
    for (let i = 0; i < 5; i++) {
        window.scrollTo(0, document.body.scrollHeight);
        await sleep(400);
        const h = document.body.scrollHeight;
        if (h === lastHeight) break;
        lastHeight = h;
    }
    window.scrollTo(0, 0);

    // ── 2. EXPAND COLLAPSED SECTIONS ────────────────────────────────────────
    // Selettori generici che coprono Bootstrap, Foundation, Tailwind,
    // Material UI, custom accordion, <details>/<summary>, submenu nav, ecc.
    const EXPAND_SELECTORS = [
        // WAI-ARIA collapsed
        '[aria-expanded="false"]',
        // Bootstrap 4/5
        '.accordion-button.collapsed',
        '[data-bs-toggle="collapse"]',
        '[data-toggle="collapse"]',
        // Tabs (seleziona solo quelle non attive)
        '[role="tab"]:not([aria-selected="true"])',
        '[data-bs-toggle="tab"]',
        '[data-toggle="tab"]',
        // Details/Summary HTML nativo
        'details:not([open]) > summary',
        // Generici "show more / leggi di più"
        '[class*="show-more"]',
        '[class*="read-more"]',
        '[class*="expand"]',
        // Submenu nav items con figli nascosti
        'nav li.has-children > a',
        'nav li.menu-item-has-children > a',
        '.nav-item.dropdown > .nav-link',
        // Materialize / Foundation
        '.collapsible-header',
        '[data-accordion-item]',
    ];

    // Helper: salta elementi che NON vogliamo aprire (cookie banner, chat, ecc.)
    const shouldSkip = el => !!el.closest(
        '[id*="cookie"], [class*="cookie"], [id*="chat"], [class*="chat-widget"], ' +
        '[id*="gdpr"], [class*="gdpr"], [id*="popup"], [class*="popup"]'
    );

    // Prima passata: tutti i trigger visibili (non cookie/chat)
    for (const sel of EXPAND_SELECTORS) {
        document.querySelectorAll(sel).forEach(trigger => {
            try {
                if (shouldSkip(trigger)) return;
                if (trigger.tagName === 'SUMMARY') {
                    // Apre il <details> direttamente senza click (più affidabile)
                    trigger.parentElement.setAttribute('open', '');
                } else {
                    trigger.click();
                }
            } catch (_) {}
        });
    }
    await sleep(500);

    // Seconda passata: alcuni framework animano l'apertura,
    // riapri quelli che risultano ancora chiusi
    document.querySelectorAll('[aria-expanded="false"]').forEach(trigger => {
        try {
            if (shouldSkip(trigger)) return;
            trigger.click();
        } catch (_) {}
    });
    await sleep(300);

    // ── 3. LAZY-LOAD IMMAGINI / CONTENUTI (Intersection Observer trick) ──────
    // Forza il trigger degli IntersectionObserver scorrendo l'intera pagina
    const totalHeight = document.body.scrollHeight;
    const step = Math.max(300, Math.floor(totalHeight / 10));
    for (let pos = 0; pos <= totalHeight; pos += step) {
        window.scrollTo(0, pos);
        await sleep(80);
    }
    window.scrollTo(0, 0);
    await sleep(300);

    // ── 4. PAGINATED TABLES ───────────────────────────────────────────────────

    // 4a. FooTable / NinjaTable (AJAX pagination) ─────────────────────────────
    // FooTable carica le righe via AJAX: ogni click su "next" sostituisce il
    // contenuto del <tbody> con le righe della pagina successiva. Quindi alla
    // fine del giro dei click, nel DOM c'è SOLO l'ultima pagina visitata.
    //
    // Strategia: per ogni pagina visitata, copiamo le righe in una <table>
    // sostitutiva che accumuliamo fuori dal DOM. Alla fine sostituiamo il
    // <tbody> originale con tutte le righe raccolte e rimuoviamo la UI di
    // paginazione, così il markdown generator vede una tabella piatta completa.
    for (const table of document.querySelectorAll('table.ninja_footable, table.foo-table, table.footable')) {
        const tbody = table.querySelector('tbody');
        const tfoot = table.querySelector('tfoot');
        if (!tbody || !tfoot) continue;

        // Verifica che ci sia davvero paginazione attiva
        const firstNext = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
        if (!firstNext) continue; // tabella a pagina unica, niente da fare

        const allRows = []; // accumulatore righe di tutte le pagine

        const MAX_PAGES = 200; // sicurezza anti-loop
        for (let page = 0; page < MAX_PAGES; page++) {
            // Cattura le righe della pagina corrente (quelle visibili nel tbody)
            tbody.querySelectorAll('tr[data-row_id]').forEach(row => {
                allRows.push(row.cloneNode(true));
            });

            // Controlla se esiste un "next" non disabilitato
            const nextLi = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
            if (!nextLi) break; // siamo all'ultima pagina, usciamo

            const nextLink = nextLi.querySelector('a.footable-page-link');
            if (!nextLink) break;

            nextLink.click();
            await sleep(400); // attende il re-render AJAX di FooTable
        }

        // Sostituisce il tbody con tutte le righe accumulate
        tbody.innerHTML = '';
        allRows.forEach(row => tbody.appendChild(row));

        // Rimuove la UI di paginazione per non inquinare il markdown
        tfoot.remove();
    }

    // 4b. DataTables ──────────────────────────────────────────────────────────
    document.querySelectorAll('.dataTables_wrapper table, table.dataTable').forEach(async table => {
        const wrapper = table.closest('.dataTables_wrapper') || table.parentElement;
        const MAX_PAGES = 50;
        for (let page = 0; page < MAX_PAGES; page++) {
            const nextBtn = wrapper.querySelector(
                '.paginate_button.next:not(.disabled):not([disabled])'
            );
            if (!nextBtn) break;
            nextBtn.click();
            await sleep(400);
        }
    });

    // 4c. Paginazione generica (aria-label / data-page) ───────────────────────
    // Cattura altri sistemi di paginazione personalizzati che usano convenzioni
    // standard (es. [data-page="next"], [aria-label="Next page"])
    const genericNextSelectors = [
        '[data-paginate] [data-page="next"]:not(.disabled)',
        '[aria-label="Next page"]:not([disabled]):not(.disabled)',
        '[aria-label="next"]:not([disabled]):not(.disabled)',
        'button[class*="next"]:not([disabled]):not(.disabled)',
    ];
    // Per evitare di ri-cliccare tabelle già gestite sopra, operiamo solo su
    // elementi NON figli di tabelle già processate
    const alreadyHandled = new Set(
        [...document.querySelectorAll('table.ninja_footable, table.foo-table, table.footable, .dataTables_wrapper')]
    );
    for (const sel of genericNextSelectors) {
        const MAX_PAGES = 30;
        for (let page = 0; page < MAX_PAGES; page++) {
            const btn = [...document.querySelectorAll(sel)].find(
                el => ![...alreadyHandled].some(handled => handled.contains(el))
            );
            if (!btn) break;
            btn.click();
            await sleep(400);
        }
    }

    // ── 5. CARICAMENTO CONTENUTI "LOAD MORE" ────────────────────────────────
    // Alcuni siti hanno un pulsante "Carica altri" che non è paginazione
    const LOAD_MORE_SELECTORS = [
        '[class*="load-more"]',
        '[class*="loadmore"]',
        '[id*="load-more"]',
        'button[class*="more"]',
    ];
    for (const sel of LOAD_MORE_SELECTORS) {
        const btn = document.querySelector(sel);
        if (btn && !shouldSkip(btn)) {
            // Max 3 click per evitare loop
            for (let i = 0; i < 3; i++) {
                btn.click();
                await sleep(600);
            }
        }
    }

    // ── 6. TABS: ATTIVA OGNI TAB E ATTENDI IL RENDER ─────────────────────────
    // Clicca ogni tab non attiva in sequenza per assicurarsi che il
    // contenuto di ciascuna sia nel DOM prima della cattura
    const tabLists = document.querySelectorAll('[role="tablist"]');
    for (const tabList of tabLists) {
        const tabs = tabList.querySelectorAll('[role="tab"]');
        for (const tab of tabs) {
            if (shouldSkip(tab)) continue;
            try {
                tab.click();
                await sleep(300);
            } catch (_) {}
        }
    }

    // ── 7. RIMUOVI RUMORE UI ─────────────────────────────────────────────────
    // ATTENZIONE: rimuoviamo DOPO aver espanso tutto per non interferire
    // con accordion / menu che usano header/nav come trigger
    const NOISE_SELECTORS = [
        'nav[role="navigation"]',
        'footer',
        '[role="banner"]',
        '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]',
        '[id*="chat"]',   '[class*="chat-widget"]',
        '[class*="share-bar"]',
        '[class*="social-share"]',
        '.wp-block-social-links',
        'iframe[src*="ads"]',
        'iframe[src*="doubleclick"]',
    ];
    NOISE_SELECTORS.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => {
            try { el.remove(); } catch (_) {}
        });
    });

})();
"""