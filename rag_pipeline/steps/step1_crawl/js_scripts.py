"""
steps/step1_crawl/js_scripts.py

Script JS iniettato da crawl4ai in ogni pagina prima della cattura.
Obiettivo: massimizzare il contenuto visibile espandendo menu, accordion,
tab, lazy-load, infinite scroll, ecc., rimanendo il più veloce possibile.

Step 8 (nuovo): sanitizzazione attributi HTML
  - Rimuove style/class dagli span inline e altri tag decorativi puri.
    Questo risolve il caso di CMS (es. TYPO3, Joomla) che emettono span con
    font-family contenenti virgolette non escapate, rompendo il parser HTML
    e causando la perdita di interi blocchi di testo nel markdown generato.
  - Rimuove l'attributo style dai tag di blocco (p, h1-h6, div, li, td, th)
    senza toccare il tag stesso.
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

    await sleep(600);

    // ── 3. LAZY-LOAD IMAGES (trigger IntersectionObserver manuale) ───────────
    document.querySelectorAll('img[data-src], img[data-lazy], img[loading="lazy"]').forEach(img => {
        try {
            if (img.dataset.src)  img.src = img.dataset.src;
            if (img.dataset.lazy) img.src = img.dataset.lazy;
        } catch (_) {}
    });

    // ── 4. PAGINAZIONE TABELLE ───────────────────────────────────────────────
    // 4a. FooTable / Ninja Tables
    const footables = document.querySelectorAll(
        'table.ninja_footable, table.foo-table, table.footable'
    );
    for (const table of footables) {
        const tbody = table.querySelector('tbody');
        const tfoot = table.querySelector('tfoot');
        if (!tbody || !tfoot) continue;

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
    const genericNextSelectors = [
        '[data-paginate] [data-page="next"]:not(.disabled)',
        '[aria-label="Next page"]:not([disabled]):not(.disabled)',
        '[aria-label="next"]:not([disabled]):not(.disabled)',
        'button[class*="next"]:not([disabled]):not(.disabled)',
    ];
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
    const LOAD_MORE_SELECTORS = [
        '[class*="load-more"]',
        '[class*="loadmore"]',
        '[id*="load-more"]',
        'button[class*="more"]',
    ];
    for (const sel of LOAD_MORE_SELECTORS) {
        const btn = document.querySelector(sel);
        if (btn && !shouldSkip(btn)) {
            for (let i = 0; i < 3; i++) {
                btn.click();
                await sleep(600);
            }
        }
    }

    // ── 6. TABS: ATTIVA OGNI TAB E ATTENDI IL RENDER ─────────────────────────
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
        'nav.breadcrumb-container',  // breadcrumb (solo navigazione, no contenuto)
        'footer',
        '[role="banner"]',
        '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]',
        '[id*="chat"]',   '[class*="chat-widget"]',
        '[class*="share-bar"]',
        '[class*="social-share"]',
        '.wp-block-social-links',
        // Pulsanti condivisione social (Twitter, LinkedIn, Facebook, …)
        '[class*="btn-share"]',
        '[class*="share-button"]',
        '[class*="btn-dropdown"][aria-expanded]',
        // Chip / tag di categorizzazione (utili per la ricerca, non per il testo)
        '[class*="chip-tag"]',
        '[class*="tags-container"]',
        // Icone decorative standalone (svg sprite use, font-awesome, ecc.)
        'svg:not(:has(text))',
        'iframe[src*="ads"]',
        'iframe[src*="doubleclick"]',
    ];
    NOISE_SELECTORS.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => {
            try { el.remove(); } catch (_) {}
        });
    });

    // ── 8. SANITIZZAZIONE ATTRIBUTI INLINE ──────────────────────────────────
    // Alcuni CMS (TYPO3, Joomla, editor WYSIWYG) emettono span con attributi
    // style contenenti virgolette non escapate, es:
    //   <span style='font-family:"Times New Roman",serif'>
    // Il browser li parsa correttamente nel DOM, ma quando crawl4ai serializza
    // l'HTML per passarlo a markdownify, le virgolette rompono il parsing e
    // l'intero contenuto dello span viene perso.
    //
    // Soluzione: per i tag puramente decorativi (span, em, i, b, strong, u, s,
    // small, sub, sup, mark, cite, q) rimuoviamo gli attributi style e class
    // dal DOM *prima* della cattura. Il testo resta intatto nel DOM, solo la
    // decorazione viene rimossa — il markdown risultante è più pulito e stabile.
    //
    // Per i tag di blocco (p, li, td, th, div, heading) rimuoviamo solo style
    // (non class, che può servire a crawl4ai per identificare il contenuto).

    const INLINE_DECORATIVE_TAGS = [
        'span', 'em', 'i', 'b', 'strong', 'u', 's',
        'small', 'sub', 'sup', 'mark', 'cite', 'q',
    ];
    const BLOCK_TAGS = ['p', 'li', 'td', 'th', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'];

    INLINE_DECORATIVE_TAGS.forEach(tag => {
        document.querySelectorAll(tag).forEach(el => {
            try {
                el.removeAttribute('style');
                el.removeAttribute('class');
            } catch (_) {}
        });
    });

    BLOCK_TAGS.forEach(tag => {
        document.querySelectorAll(tag).forEach(el => {
            try {
                el.removeAttribute('style');
                // Non rimuoviamo class dai blocchi: crawl4ai può usarla per
                // identificare aree di contenuto principale vs boilerplate
            } catch (_) {}
        });
    });

})();
"""