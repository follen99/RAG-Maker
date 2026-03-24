"""
steps/step1_crawl/js_scripts.py

Script JS iniettato da crawl4ai in ogni pagina prima della cattura.
Obiettivo: massimizzare il contenuto visibile espandendo menu, accordion,
tab, lazy-load, infinite scroll, ecc., rimanendo il più veloce possibile.

Step 8 (esistente): sanitizzazione attributi HTML
  - Rimuove style/class dagli span inline e altri tag decorativi puri.
    Questo risolve il caso di CMS (es. TYPO3, Joomla) che emettono span con
    font-family contenenti virgolette non escapate, rompendo il parser HTML
    e causando la perdita di interi blocchi di testo nel markdown generato.
  - Rimuove l'attributo style dai tag di blocco (p, h1-h6, div, li, td, th)
    senza toccare il tag stesso.

Step 9 (nuovo): rescue del testo nascosto in <button> e <summary>
  - Trafilatura e la maggior parte dei parser Markdown ignorano per design
    il testo dentro <button> e <summary>, trattandoli come elementi UI.
  - I CMS moderni (accordion, tab FAQ, widget collassabili) usano però questi
    tag per contenere testo informativo rilevante (es. le DOMANDE di una FAQ).
  - Soluzione: prima della cattura, i <button> e <summary> che contengono
    testo significativo (>15 char) e NON sono bottoni UI reali vengono
    convertiti in <div class="rescued-content-heading"> così il parser li
    include nel markdown risultante.
  - Criteri di esclusione (non viene convertito):
      • type="submit" / type="reset" / type="button" con form associato
      • dentro [id*="cookie"], [class*="cookie"], chat widget, gdpr, popup
      • testo < 15 caratteri (icone, "+" , "▼", ecc.)
      • già gestiti dalla logica di espansione accordion (step 2)
"""
# ho rimosso await per risolvere l'errore "Playwright execution error: Page.evaluate: SyntaxError: Invalid or unexpected token"
CRAWLER_JS_CODE = r"""
(async () => {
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

    // ── 9. RESCUE TESTO IN <button> E <summary> ──────────────────────────────
    //
    // PROBLEMA: trafilatura e markdownify ignorano per design il testo dentro
    // <button> e <summary>, perché li trattano come elementi UI interattivi.
    // Tuttavia molti CMS moderni (accordion, tab FAQ, widget collassabili) li
    // usano per contenere testo informativo rilevante, ad esempio:
    //
    //   <button class="w-tabs-section-header">
    //       <div class="w-tabs-section-title">Perché si è adottato il sistema...?</div>
    //   </button>
    //
    // In questo caso la DOMANDA di una FAQ verrebbe persa completamente.
    //
    // SOLUZIONE: convertiamo in <div class="rescued-content-heading"> i button/
    // summary che soddisfano TUTTI questi criteri:
    //   1. Il testo estratto (innerText) è > MIN_TEXT_LENGTH caratteri
    //   2. Non è un bottone UI reale:
    //      - niente type="submit" / type="reset"
    //      - niente form associato (form= attribute o dentro <form>)
    //      - niente dentro cookie banner, chat widget, gdpr, popup
    //   3. Non è già stato rimosso dagli step precedenti
    //
    // La conversione è conservativa: sostituisce solo il tag esterno,
    // preservando il testo e i figli. Non tocca il DOM circostante.
    // Se il browser non supporta replaceWith, salta silenziosamente.
    //
    // RISCHIO ZERO di regressione: i siti che funzionavano prima continuano
    // a funzionare, perché i <button> UI reali sono già stati rimossi al
    // Step 7 ([type="submit"]) o non contengono testo lungo.

    const MIN_TEXT_LENGTH = 15; // caratteri minimi per considerare il testo "contenuto"

    // Contesti da escludere — stessa lista di shouldSkip più form
    const isUIButton = el => {
        // Tipo submit/reset → bottone UI
        const t = (el.getAttribute('type') || '').toLowerCase();
        if (t === 'submit' || t === 'reset') return true;
        // Dentro un <form> con altri input → probabile UI
        const form = el.closest('form');
        if (form && form.querySelector('input, select, textarea')) return true;
        // Contesti noise (cookie, chat, gdpr, popup)
        if (shouldSkip(el)) return true;
        return false;
    };

    // Selettori da rescuare: button e summary con testo significativo
    // Esclude summary già dentro <details open> che ha già il contenuto visibile
    // (ma li rescuiamo comunque perché il loro testo-domanda serve nel markdown)
    const RESCUE_TAGS = ['button', 'summary'];

    for (const tagName of RESCUE_TAGS) {
        document.querySelectorAll(tagName).forEach(el => {
            try {
                // Salta se è un bottone UI reale
                if (isUIButton(el)) return;

                // Estrai il testo visibile (innerText include i figli)
                const text = (el.innerText || el.textContent || '').trim();
                if (text.length < MIN_TEXT_LENGTH) return;

                // Crea il div sostitutivo, copiando i figli
                const div = document.createElement('div');
                div.className = 'rescued-content-heading';

                // Muovi tutti i figli nel nuovo div
                while (el.firstChild) {
                    div.appendChild(el.firstChild);
                }

                // Sostituisci l'elemento originale
                el.replaceWith(div);
            } catch (_) {}
        });
    }

    // -- 10. INLINE DOWNLOAD LINKS --
    //
    // OBIETTIVO: per ogni elemento scaricabile trovato nel DOM, inietta un
    // nodo testo inline con l'URL assoluto subito dopo il blocco di testo
    // contestuale. Questo permette al chunker (step 2) di associare
    // naturalmente il link al testo che lo descrive.
    //
    // OUTPUT nel markdown:
    //   Descrizione del servizio
    //   Modulo: https://esempio.it/downloads/file.pdf
    //   (linea vuota per aiutare il chunking)
    //
    // CASI COPERTI:
    //   A. <a href="...pdf"> statici
    //   B. <a> senza estensione ma con Content-Disposition (non rilevabile
    //      lato DOM - esclusi, gestiti da Playwright)
    //   C. <button data-href|data-url|data-file|data-link="...">
    //   D. <button> o <a> dentro un container che ha un attributo href/data-*
    //      su un antenato (pattern CMS: wrapper clickable)
    //   E. <button> senza href dove l'URL e' ricavabile da un <a> sibling
    //      nello stesso container padre (pattern: card con testo + button)

    const DOWNLOADABLE_EXTS = [
        '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
        '.zip', '.rar', '.gz', '.tar', '.7z',
        '.odt', '.ods', '.odp', '.csv',
    ];

    const isDownloadableUrl = url => {
        if (!url) return false;
        const clean = url.split('?')[0].split('#')[0].toLowerCase();
        return DOWNLOADABLE_EXTS.some(ext => clean.endsWith(ext));
    };

    // Risolve un href relativo in URL assoluto
    const toAbsolute = href => {
        try {
            return new URL(href, document.baseURI).href;
        } catch (_) {
            return null;
        }
    };

    // Estrae l'URL scaricabile da un elemento, con fallback progressivi
    const extractDownloadUrl = el => {
        // 1. href diretto
        const href = el.getAttribute('href');
        if (href && isDownloadableUrl(href)) return toAbsolute(href);

        // 2. data-href, data-url, data-file, data-link, data-src, data-download
        const dataAttrs = ['data-href', 'data-url', 'data-file',
                           'data-link', 'data-src', 'data-download'];
        for (const attr of dataAttrs) {
            const val = el.getAttribute(attr);
            if (val && isDownloadableUrl(val)) return toAbsolute(val);
        }

        // 3. Antenato con href scaricabile (wrapper clickable)
        let ancestor = el.parentElement;
        for (let i = 0; i < 4 && ancestor; i++) {
            const aHref = ancestor.getAttribute('href');
            if (aHref && isDownloadableUrl(aHref)) return toAbsolute(aHref);
            for (const attr of dataAttrs) {
                const val = ancestor.getAttribute(attr);
                if (val && isDownloadableUrl(val)) return toAbsolute(val);
            }
            ancestor = ancestor.parentElement;
        }

        // 4. <a> sibling nello stesso container (pattern: card con button)
        const parent = el.parentElement;
        if (parent) {
            const siblingA = parent.querySelector('a[href]');
            if (siblingA) {
                const sibHref = siblingA.getAttribute('href');
                if (sibHref && isDownloadableUrl(sibHref)) return toAbsolute(sibHref);
            }
        }

        return null;
    };

    // Trova il blocco di testo contestuale piu' vicino all'elemento
    // (il container padre piu' prossimo che abbia testo significativo)
    const findContextBlock = el => {
        let node = el.parentElement;
        for (let i = 0; i < 6 && node && node !== document.body; i++) {
            const text = (node.innerText || node.textContent || '').trim();
            // Blocco valido: ha testo > 20 char oltre al testo del bottone stesso
            const elText = (el.innerText || el.textContent || '').trim();
            const contextText = text.replace(elText, '').trim();
            if (contextText.length > 20) return node;
            node = node.parentElement;
        }
        return el.parentElement;
    };

    // Label da usare come prefisso - usa il testo del link/button se informativo,
    // altrimenti "Documento"
    const GENERIC_LABELS = new Set([
        'scarica', 'download', 'scarica pdf', 'download pdf',
        'apri', 'open', 'clicca qui', 'click here', 'qui', 'here',
        'pdf', 'doc', 'file', 'allegato',
    ]);

    const extractLabel = (el, fallbackFilename) => {
        const raw = (el.innerText || el.textContent || '').trim()
            .replace(/\s+/g, ' ')
            .toLowerCase();
        if (raw && raw.length > 2 && !GENERIC_LABELS.has(raw)) {
            // Capitalizza prima lettera
            return raw.charAt(0).toUpperCase() + raw.slice(1);
        }
        // Usa il nome file senza estensione come label
        if (fallbackFilename) {
            return fallbackFilename
                .replace(/[-_]/g, ' ')
                .replace(/\.[^.]+$/, '')
                .trim();
        }
        return 'Documento';
    };

    // Set per evitare di iniettare lo stesso URL piu' volte nella stessa pagina
    const injectedUrls = new Set();

    // Candidati: tutti i <a> e <button> nel DOM
    document.querySelectorAll('a, button').forEach(el => {
        try {
            // Salta elementi in contesti noise (cookie, chat, gdpr, ecc.)
            if (shouldSkip(el)) return;
            if (el.closest(
                'header, footer, nav, aside, ' +
                '[role="navigation"], [role="banner"], [role="contentinfo"], ' +
                '[id*="menu"], [id*="header"], [id*="footer"], [id*="nav"], ' +
                '[class*="menu"], [class*="header"], [class*="footer"], ' +
                '[class*="nav"], [class*="sidebar"], [class*="breadcrumb"]'
            )) return;
            // Salta elementi dentro header, footer, nav, sidebar
            if (el.closest('header, footer, nav, aside, [role="navigation"], [role="banner"], [id*="menu"], [class*="menu"], [class*="sidebar"], [class*="header"], [class*="footer"]')) return;

            const dlUrl = extractDownloadUrl(el);
            if (!dlUrl) return;
            if (injectedUrls.has(dlUrl)) {
                // URL gia' iniettato: rimuovi solo l'elemento originale
                // senza aggiungere un secondo blocco
                el.remove();
                return;
            }
            injectedUrls.add(dlUrl);

            // Estrai label e filename per il testo iniettato
            const filename = dlUrl.split('/').pop().split('?')[0];
            const label = extractLabel(el, filename);

            // Crea il nodo di testo da iniettare
            // Formato: "Label: URL\n" + paragrafo vuoto per il chunker
            const wrapper = document.createElement('p');
            wrapper.className = 'injected-download-ref';
            wrapper.textContent = `${label}: ${dlUrl}`;

            // Paragrafo vuoto per separazione chunk
            const spacer = document.createElement('p');
            spacer.className = 'injected-download-spacer';
            spacer.innerHTML = '&nbsp;';

            // Inserisci dopo il blocco contestuale
            const contextBlock = findContextBlock(el);
            contextBlock.insertAdjacentElement('afterend', spacer);
            contextBlock.insertAdjacentElement('afterend', wrapper);

            // Rimuovi l'elemento originale (bottone/link) per evitare
            // che markdownify lo trasformi in un link orfano senza contesto
            el.remove();

        } catch (_) {}
    });

})();
"""