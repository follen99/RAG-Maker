# Project Context: website

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 41.84 KB | Est. Tokens: ~10,712
📁 website/
├── 📄 README.md (12.9% | ~1.4k t)
├── 📁 docs/
├── 📄 index.html (60.8% | ~6.5k t)
├── 📁 resources/ (10.3% | ~1.1k t)
│   ├── 📄 blog.html (6.0% | ~647t)
│   └── 📄 webinars.html (4.3% | ~462t)
├── 📄 server.py (4.2% | ~451t)
└── 📁 tech/ (11.8% | ~1.3k t)
    ├── 📄 api.html (5.3% | ~572t)
    └── 📄 stack.html (6.5% | ~697t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: README.md ---

# 🧪 TestSite Pro - Piattaforma di Test per Web Scraper

Sito web di controllo progettato per testare in modo professionale l'efficacia di web scraper, 
in particolare per sistemi RAG (Retrieval Augmented Generation).

## 📋 Ground Truth - Cosa Contiene Questo Sito

### Pagine Web (8 totali)
1. **index.html** - Homepage con contenuti dinamici
2. **tech/stack.html** - Stack tecnologico (Livello 2)
3. **tech/api.html** - Documentazione API (Livello 2)
4. **resources/blog.html** - Blog tecnico (Livello 2)
5. **resources/webinars.html** - Webinar passati (Livello 2)

### Documenti PDF (5 totali)
1. `whitepaper-ai-2024.pdf` - Whitepaper 24 pagine
2. `case-study-finance.pdf` - Case study 12 pagine
3. `guida-implementazione-rag.pdf` - Guida tecnica 45 pagine
4. `brochure-servizi.pdf` - Brochure 8 pagine
5. `condizioni-commerciali.pdf` - Listino prezzi 6 pagine

### Elementi Dinamici da Testare

#### 1. Accordion (3 sezioni)
- Consulenza AI Strategica
- Sviluppo Chatbot Avanzati
- Automazione Processi (RPA)

**Test:** Lo scraper deve espandere tutti gli accordion per catturare il contenuto.

#### 2. Tab Dinamici (3 tab)
- Finanza (FinAlytics Pro)
- Sanità (MediScan AI)
- Retail (RetailMind)

**Test:** Lo scraper deve catturare il contenuto di TUTTI i tab, non solo quello attivo.

#### 3. Lazy Loading (2s delay)
- Testimonial clienti caricati via JavaScript dopo 2 secondi

**Test:** Lo scraper deve aspettare il caricamento o espandere il contenuto.

#### 4. Contenuto Interattivo
- Informazioni di contatto nascoste in un modal

**Test:** Richiede simulazione di click per essere rivelato.

#### 5. Tabelle Dati
- Performance aziendali 2020-2024
- Confronto Vector DB

**Test:** I dati tabellari devono essere preservati in formato leggibile.

## 🚀 Come Usare

### 1. Avvia il Server di Test
```bash
cd test_website
python server.py
```

Il sito sarà disponibile su `http://localhost:8000`

### 2. Configura lo Scraper
Modifica `src/config.py`:
```python
START_URL = "http://localhost:8000"
MAX_DEPTH = 2
```

### 3. Esegui lo Scraper
```bash
python main.py
```

### 4. Valida i Risultati
Controlla la cartella `knowledge_base/`:

```bash
# Conta i file markdown generati
ls -la knowledge_base/markdown/ | wc -l
# Atteso: 5 file

# Conta i PDF scaricati
ls -la knowledge_base/docs/ | wc -l
# Atteso: 5 file

# Verifica contenuto
head -50 knowledge_base/markdown/openandeat_on_render_com_index.md
```

## ✅ Checklist di Validazione Completa

### Quantitativo
- [ ] 5 file markdown generati (una per pagina)
- [ ] 5 PDF scaricati in `docs/`
- [ ] Nessun errore nel log
- [ ] Crawling completato senza timeout

### Qualitativo - Contenuto
- [ ] **Metadati:** Ogni file .md contiene URL e Title
- [ ] **Info Azienda:** Nome, PIVA, sede, dipendenti presenti
- [ ] **Accordion:** Tutti e 3 i servizi con dettagli completi
- [ ] **Tab:** Contenuto Finanza, Sanità E Retail presente
- [ ] **Testimonial:** Citazioni clienti presenti (se supportato)
- [ ] **Tabelle:** Dati 2020-2024 leggibili

### Qualitativo - Pulizia
- [ ] Nessun "Menu", "Cerca", "Torna su" nel testo
- [ ] Nessun footer/header nel contenuto
- [ ] Link rimossi (se IGNORE_LINKS = True) o formattati correttamente
- [ ] No linee vuote eccessive (>2 consecutive)

## 🔧 Modalità di Testing Alternative

### 1. Testing con Siti Reali (Controllo Limitato)
```python
# Siti con contenuto dinamico noto
START_URL = "https://quotes.toscrape.com/js/"  # JS-rendered quotes
START_URL = "https://angular.io/docs"          # Angular docs
START_URL = "https://react.dev/learn"          # React docs
```

**Pro:** Test su casi reali
**Contro:** Ground truth non noto a priori

### 2. Testing con Wayback Machine
```python
# Usa snapshot storici dove conosci il contenuto
START_URL = "https://webcache.googleusercontent.com/search?q=..."
```

### 3. Testing Differenziale
```python
# Confronta output del tuo scraper vs libreria di riferimento
# Es: confronta con scrapy + playwright vs il tuo crawler
```

### 4. Testing Property-Based
```python
# Genera pagine HTML random con contenuto noto
# Verifica che lo scraper preservi sempre certe proprietà
# Es: "se c'è un <h1>, deve essere nel markdown"
```

### 5. Testing con Headless Browser di Riferimento
```python
# Usa Playwright direttamente per estrarre il "ground truth"
# poi confronta con il tuo crawler
```

## 📊 Metriche di Valutazione

### Recall Contenuto
```
Recall = (Contenuto estratto rilevante / Contenuto totale rilevante) * 100
Target: > 95%
```

### Precisione Pulizia
```
Precision = (Contenuto utile / Contenuto totale estratto) * 100
Target: > 90% (poco noise)
```

### Completezza Link
```
Link Coverage = (Link seguiti / Link totali validi) * 100
Target: 100% (dentro MAX_DEPTH)
```

## 🐛 Problemi Noti da Verificare

1. **Accordion non espansi:** Se lo scraper non simula click, perde il contenuto
2. **Tab inattivi:** Solo il tab attivo è nel DOM, gli altri sono nascosti
3. **Lazy loading:** Contenuto caricato dopo scroll/interazione
4. **Infinite scroll:** Alcuni siti caricano contenuto allo scroll
5. **PDF link:** Alcuni link PDF sono intercettati da JS e non sono href diretti

## 📝 Note Tecniche

- Il sito usa solo vanilla JS (no framework) per massima compatibilità
- I PDF sono file PDF validi (minimale ma struttura corretta)
- Tutti i link sono relativi per funzionare su qualsiasi dominio
- Il design è responsive ma testato principalmente per desktop

---

**Creato per:** rag_scraper_v2  
**Data:** 2024  
**Versione:** 1.0


--- END OF FILE: README.md ---
----------------------------------------

--- START OF FILE: index.html ---

<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>TestSite Pro - Piattaforma di Test per Web Scraper</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', system-ui, sans-serif;
            line-height: 1.6;
            color: #333;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
        }
        .container {
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
        }
        header {
            background: rgba(255,255,255,0.95);
            backdrop-filter: blur(10px);
            padding: 2rem;
            border-radius: 20px;
            margin-bottom: 2rem;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
        }
        h1 {
            font-size: 2.5rem;
            background: linear-gradient(135deg, #667eea, #764ba2);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 0.5rem;
        }
        .subtitle {
            color: #666;
            font-size: 1.1rem;
        }
        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(350px, 1fr));
            gap: 2rem;
        }
        .card {
            background: rgba(255,255,255,0.95);
            backdrop-filter: blur(10px);
            padding: 2rem;
            border-radius: 20px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            transition: transform 0.3s ease, box-shadow 0.3s ease;
        }
        .card:hover {
            transform: translateY(-5px);
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
        }
        .card h2 {
            color: #667eea;
            margin-bottom: 1rem;
            font-size: 1.5rem;
        }
        .dynamic-content {
            background: #f8f9fa;
            padding: 1rem;
            border-radius: 10px;
            margin: 1rem 0;
            border-left: 4px solid #667eea;
        }
        .accordion {
            margin: 1rem 0;
        }
        .accordion-item {
            border: 1px solid #e0e0e0;
            border-radius: 8px;
            margin-bottom: 0.5rem;
            overflow: hidden;
        }
        .accordion-header {
            background: #f8f9fa;
            padding: 1rem;
            cursor: pointer;
            display: flex;
            justify-content: space-between;
            align-items: center;
            transition: background 0.3s;
        }
        .accordion-header:hover {
            background: #e9ecef;
        }
        .accordion-content {
            padding: 1rem;
            display: none;
            background: white;
        }
        .accordion-content.active {
            display: block;
        }
        .btn {
            display: inline-block;
            padding: 0.8rem 1.5rem;
            background: linear-gradient(135deg, #667eea, #764ba2);
            color: white;
            text-decoration: none;
            border-radius: 8px;
            margin: 0.5rem 0.5rem 0.5rem 0;
            transition: transform 0.2s, box-shadow 0.2s;
        }
        .btn:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }
        .hidden-content {
            display: none;
        }
        .tab-container {
            margin: 1rem 0;
        }
        .tab-buttons {
            display: flex;
            gap: 0.5rem;
            margin-bottom: 1rem;
        }
        .tab-btn {
            padding: 0.5rem 1rem;
            border: none;
            background: #e0e0e0;
            cursor: pointer;
            border-radius: 5px;
            transition: all 0.3s;
        }
        .tab-btn.active {
            background: #667eea;
            color: white;
        }
        .tab-content {
            display: none;
            padding: 1rem;
            background: #f8f9fa;
            border-radius: 8px;
        }
        .tab-content.active {
            display: block;
        }
        .pdf-list {
            list-style: none;
        }
        .pdf-list li {
            padding: 0.5rem 0;
            border-bottom: 1px solid #eee;
        }
        .pdf-list a {
            color: #667eea;
            text-decoration: none;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        .pdf-list a:hover {
            text-decoration: underline;
        }
        .nested-section {
            margin-left: 2rem;
            padding: 1rem;
            border-left: 2px solid #ddd;
        }
        .load-more-btn {
            background: #28a745;
            margin-top: 1rem;
        }
        .lazy-content {
            opacity: 0;
            transition: opacity 0.5s;
        }
        .lazy-content.loaded {
            opacity: 1;
        }
        footer {
            text-align: center;
            padding: 2rem;
            color: rgba(255,255,255,0.8);
            margin-top: 2rem;
        }
        .test-data-table {
            width: 100%;
            border-collapse: collapse;
            margin: 1rem 0;
        }
        .test-data-table th, .test-data-table td {
            padding: 0.75rem;
            text-align: left;
            border-bottom: 1px solid #ddd;
        }
        .test-data-table th {
            background: #667eea;
            color: white;
        }
        .modal-trigger {
            background: #dc3545;
        }
        #secret-modal {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            justify-content: center;
            align-items: center;
            z-index: 1000;
        }
        .modal-content {
            background: white;
            padding: 2rem;
            border-radius: 10px;
            max-width: 500px;
        }
    </style>
</head>
<body>
    <nav style="background: rgba(0,0,0,0.1); padding: 1rem; text-align: center;">
        <a href="#home" style="color: white; margin: 0 1rem;">Home</a>
        <a href="#docs" style="color: white; margin: 0 1rem;">Documentazione</a>
        <a href="#products" style="color: white; margin: 0 1rem;">Prodotti</a>
        <a href="#deep" style="color: white; margin: 0 1rem;">Sezione Profonda</a>
    </nav>

    <div class="container">
        <header id="home">
            <h1>🔬 TestSite Pro</h1>
            <p class="subtitle">Piattaforma di riferimento per testare l'efficacia di web scraper su contenuti dinamici, documenti e strutture complesse.</p>
            <p style="margin-top: 1rem; color: #888;">
                <strong>Ground Truth:</strong> Questo sito contiene esattamente 15 sezioni informative, 5 PDF scaricabili, 
                3 livelli di profondità di link, contenuti in accordion, tab dinamici, e dati caricati via JavaScript.
            </p>
        </header>

        <div class="grid">
            <!-- CARD 1: Contenuto Statico Base -->
            <div class="card">
                <h2>📄 Informazioni Aziendali (Statico)</h2>
                <p><strong>Nome Azienda:</strong> TechNova Solutions S.p.A.</p>
                <p><strong>Fondazione:</strong> 15 Marzo 2018</p>
                <p><strong>Sede:</strong> Via dell'Innovazione 42, 20134 Milano, Italia</p>
                <p><strong>Partita IVA:</strong> IT12345678901</p>
                <p><strong>Dipendenti:</strong> 150</p>
                <p><strong>Settore:</strong> Intelligenza Artificiale e Automazione</p>
                <p style="margin-top: 1rem;">
                    TechNova Solutions è un'azienda leader nello sviluppo di soluzioni AI per l'automazione dei processi aziendali. 
                    Fondata da un team di ingegneri del Politecnico di Milano, l'azienda ha rapidamente scalato posizioni nel mercato 
                    italiano ed europeo, ottenendo riconoscimenti internazionali per le sue piattaforme di machine learning.
                </p>
            </div>

            <!-- CARD 2: Accordion Dinamico -->
            <div class="card">
                <h2>📋 Servizi (Accordion Dinamico)</h2>
                <div class="accordion">
                    <div class="accordion-item">
                        <div class="accordion-header" onclick="toggleAccordion(this)">
                            <span>Consulenza AI Strategica</span>
                            <span>▼</span>
                        </div>
                        <div class="accordion-content">
                            <p>Il nostro team di esperti analizza i processi aziendali per identificare opportunità di automazione tramite intelligenza artificiale. Offriamo:</p>
                            <ul style="margin-left: 1.5rem; margin-top: 0.5rem;">
                                <li>Audit completo dei processi esistenti</li>
                                <li> roadmap di implementazione AI</li>
                                <li>ROI analysis e business case</li>
                                <li>Formazione del management</li>
                            </ul>
                            <p style="margin-top: 0.5rem;"><strong>Prezzo:</strong> Da €5.000</p>
                        </div>
                    </div>
                    <div class="accordion-item">
                        <div class="accordion-header" onclick="toggleAccordion(this)">
                            <span>Sviluppo Chatbot Avanzati</span>
                            <span>▼</span>
                        </div>
                        <div class="accordion-content">
                            <p>Creiamo chatbot conversazionali basati su Large Language Models (LLM) integrati con i vostri sistemi aziendali. Caratteristiche:</p>
                            <ul style="margin-left: 1.5rem; margin-top: 0.5rem;">
                                <li>Integrazione con GPT-4, Claude, Llama</li>
                                <li>RAG (Retrieval Augmented Generation)</li>
                                <li>Multi-lingua support</li>
                                <li>Analytics dashboard</li>
                            </ul>
                        </div>
                    </div>
                    <div class="accordion-item">
                        <div class="accordion-header" onclick="toggleAccordion(this)">
                            <span>Automazione Processi (RPA)</span>
                            <span>▼</span>
                        </div>
                        <div class="accordion-content">
                            <p>Implementiamo soluzioni Robotic Process Automation per eliminare task ripetitivi. Include:</p>
                            <ul style="margin-left: 1.5rem; margin-top: 0.5rem;">
                                <li>Data entry automation</li>
                                <li>Report generation automatica</li>
                                <li>Integrazione API legacy</li>
                                <li>Monitoraggio 24/7</li>
                            </ul>
                        </div>
                    </div>
                </div>
            </div>

            <!-- CARD 3: Tab Dinamici -->
            <div class="card">
                <h2>🗂️ Prodotti per Settore (Tab Dinamici)</h2>
                <div class="tab-container">
                    <div class="tab-buttons">
                        <button class="tab-btn active" onclick="switchTab('finance')">Finanza</button>
                        <button class="tab-btn" onclick="switchTab('health')">Sanità</button>
                        <button class="tab-btn" onclick="switchTab('retail')">Retail</button>
                    </div>
                    <div id="finance" class="tab-content active">
                        <h3>FinAlytics Pro</h3>
                        <p>Piattaforma di analisi predittiva per il settore finanziario. Utilizza modelli di deep learning per:</p>
                        <ul>
                            <li>Previsione trend di mercato con 85% accuracy</li>
                            <li>Detection anomalie nelle transazioni</li>
                            <li>Automated trading strategies</li>
                            <li>Risk assessment in real-time</li>
                        </ul>
                        <p><strong>Clienti:</strong> Banche, assicurazioni, hedge funds</p>
                    </div>
                    <div id="health" class="tab-content">
                        <h3>MediScan AI</h3>
                        <p>Sistema di analisi diagnostica assistita per immagini mediche. Approvato CE come dispositivo medico classe IIa.</p>
                        <ul>
                            <li>Analisi radiografie e TAC</li>
                            <li>Segmentazione automatica tumori</li>
                            <li>Report generation per radiologi</li>
                            <li>Integrazione con PACS</li>
                        </ul>
                        <p><strong>Clienti:</strong> Ospedali, cliniche private, centri diagnostici</p>
                    </div>
                    <div id="retail" class="tab-content">
                        <h3>RetailMind</h3>
                        <p>Ottimizzazione inventory e pricing dinamico per il retail fisico e online.</p>
                        <ul>
                            <li>Demand forecasting</li>
                            <li>Dynamic pricing engine</li>
                            <li>Customer segmentation</li>
                            <li>Churn prediction</li>
                        </ul>
                        <p><strong>Clienti:</strong> Catene di negozi, e-commerce, franchising</p>
                    </div>
                </div>
            </div>

            <!-- CARD 4: Documenti PDF -->
            <div class="card" id="docs">
                <h2>📥 Documenti Scaricabili (PDF)</h2>
                <p>Questi documenti devono essere scaricati e indicizzati dal sistema RAG:</p>
                <ul class="pdf-list">
                    <li>
                        <a href="/docs/whitepaper-ai-2024.pdf" download>
                            📄 Whitepaper: Stato dell'AI in Italia 2024
                        </a>
                        <span style="color: #888; font-size: 0.9rem;">- 24 pagine, analisi completa del mercato AI italiano</span>
                    </li>
                    <li>
                        <a href="/docs/case-study-finance.pdf" download>
                            📄 Case Study: Automazione Banca Nazionale
                        </a>
                        <span style="color: #888; font-size: 0.9rem;">- 12 pagine, risultati concreti di implementazione RPA</span>
                    </li>
                    <li>
                        <a href="/docs/guida-implementazione-rag.pdf" download>
                            📄 Guida Tecnica: Implementazione Sistemi RAG
                        </a>
                        <span style="color: #888; font-size: 0.9rem;">- 45 pagine, best practices e architetture</span>
                    </li>
                    <li>
                        <a href="/docs/brochure-servizi.pdf" download>
                            📄 Brochure Servizi TechNova
                        </a>
                        <span style="color: #888; font-size: 0.9rem;">- 8 pagine, overview servizi aziendali</span>
                    </li>
                    <li>
                        <a href="/docs/condizioni-commerciali.pdf" download>
                            📄 Condizioni Commerciali e Listino Prezzi
                        </a>
                        <span style="color: #888; font-size: 0.9rem;">- 6 pagine, pricing dettagliato</span>
                    </li>
                </ul>
            </div>

            <!-- CARD 5: Contenuto Lazy Loading -->
            <div class="card">
                <h2>⏳ Contenuto Caricato Dinamicamente</h2>
                <p>Questi dati vengono caricati via JavaScript dopo 2 secondi dal load della pagina:</p>
                <div id="lazy-container" class="dynamic-content">
                    <p style="color: #888;">Caricamento dati in corso...</p>
                </div>
                <button class="btn load-more-btn" onclick="loadMoreContent()">Carica Altri Testimonial</button>
                <div id="more-testimonials" style="margin-top: 1rem;"></div>
            </div>

            <!-- CARD 6: Tabella Dati Strutturati -->
            <div class="card">
                <h2>📊 Performance Aziendali (Dati Tabellari)</h2>
                <table class="test-data-table">
                    <thead>
                        <tr>
                            <th>Anno</th>
                            <th>Fatturato</th>
                            <th>Clienti</th>
                            <th>Progetti</th>
                            <th>Soddisfazione</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr>
                            <td>2020</td>
                            <td>€1.2M</td>
                            <td>12</td>
                            <td>24</td>
                            <td>94%</td>
                        </tr>
                        <tr>
                            <td>2021</td>
                            <td>€2.8M</td>
                            <td>28</td>
                            <td>56</td>
                            <td>96%</td>
                        </tr>
                        <tr>
                            <td>2022</td>
                            <td>€5.4M</td>
                            <td>45</td>
                            <td>89</td>
                            <td>97%</td>
                        </tr>
                        <tr>
                            <td>2023</td>
                            <td>€8.9M</td>
                            <td>67</td>
                            <td>134</td>
                            <td>98%</td>
                        </tr>
                        <tr>
                            <td>2024</td>
                            <td>€12.5M</td>
                            <td>89</td>
                            <td>178</td>
                            <td>98%</td>
                        </tr>
                    </tbody>
                </table>
                <p style="margin-top: 1rem; font-size: 0.9rem; color: #666;">
                    <strong>Nota:</strong> Dati certificati da Deloitte. CAGR 2020-2024: 103%
                </p>
            </div>

            <!-- CARD 7: Contenuto Nascosto -->
            <div class="card">
                <h2>🔐 Contenuto Interattivo (Modal)</h2>
                <p>Questo contenuto richiede interazione utente per essere rivelato:</p>
                <button class="btn modal-trigger" onclick="openModal()">Mostra Informazioni Riservate</button>
                <div id="modal-info" style="display: none; margin-top: 1rem; padding: 1rem; background: #fff3cd; border-radius: 8px;">
                    <h4>🔒 Dati Sensibili Aziendali</h4>
                    <p><strong>Contatto Diretto CEO:</strong> marco.rossi@technova.it</p>
                    <p><strong>Numero Diretto:</strong> +39 02 1234 5678</p>
                    <p><strong>Indirizzo Sede Legale:</strong> Corso Italia 100, 20122 Milano</p>
                    <p><strong>Capitale Sociale:</strong> €500.000 i.v.</p>
                    <p><strong>Certificazioni:</strong> ISO 27001, ISO 9001, GDPR Compliant</p>
                </div>
            </div>

            <!-- CARD 8: Link a Sezione Profonda -->
            <div class="card" id="deep">
                <h2>🔗 Navigazione Profonda</h2>
                <p>Questa sezione contiene link a pagine di secondo e terzo livello:</p>
                <div class="nested-section">
                    <h4>Livello 1: Area Tecnica</h4>
                    <a href="/tech/stack" class="btn">Stack Tecnologico</a>
                    <a href="/tech/api" class="btn">Documentazione API</a>
                </div>
                <div class="nested-section">
                    <h4>Livello 1: Risorse</h4>
                    <a href="/resources/blog" class="btn">Blog Tecnico</a>
                    <a href="/resources/webinars" class="btn">Webinar Passati</a>
                </div>
            </div>
        </div>

        <div class="card" style="margin-top: 2rem; background: linear-gradient(135deg, #667eea22, #764ba222);">
            <h2>🎯 Checklist di Validazione per lo Scraper</h2>
            <p>Per verificare che lo scraper abbia catturato tutto correttamente, controllare:</p>
            <ol style="margin-left: 2rem; line-height: 2;">
                <li>✅ <strong>Metadati:</strong> URL e Title correttamente estratti per ogni pagina</li>
                <li>✅ <strong>Contenuto Statico:</strong> Info aziendali complete (nome, PIVA, sede, dipendenti)</li>
                <li>✅ <strong>Accordion:</strong> Tutti e 3 i servizi espansi con dettagli completi</li>
                <li>✅ <strong>Tab:</strong> Contenuto di tutti e 3 i settori (Finanza, Sanità, Retail)</li>
                <li>✅ <strong>PDF:</strong> Tutti e 5 i documenti scaricati in /knowledge_base/docs/</li>
                <li>✅ <strong>Dati Dinamici:</strong> Testimonial caricati dopo 2s presenti nel markdown</li>
                <li>✅ <strong>Tabelle:</strong> Dati 2020-2024 preservati in formato leggibile</li>
                <li>✅ <strong>Contenuto Nascosto:</strong> Info modal presenti (se interazione simulata)</li>
                <li>✅ <strong>Link Profondi:</strong> Pagine /tech/* e /resources/* raggiunte</li>
                <li>✅ <strong>Noise Rimosso:</strong> Nessun "Menu", "Cerca", "Torna su" nel testo</li>
            </ol>
        </div>
    </div>

    <footer>
        <p>© 2024 TestSite Pro - Creato per testing di Web Scraper RAG</p>
        <p style="font-size: 0.9rem; margin-top: 0.5rem;">
            Questo footer dovrebbe essere rimosso dal processor (REMOVE_NAV_FOOTER = True)
        </p>
    </footer>

    <script>
        // Accordion functionality
        function toggleAccordion(header) {
            const content = header.nextElementSibling;
            const arrow = header.querySelector('span:last-child');
            content.classList.toggle('active');
            arrow.textContent = content.classList.contains('active') ? '▲' : '▼';
        }

        // Tab functionality
        function switchTab(tabId) {
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.getElementById(tabId).classList.add('active');
            event.target.classList.add('active');
        }

        // Modal functionality
        function openModal() {
            const modal = document.getElementById('modal-info');
            modal.style.display = modal.style.display === 'none' ? 'block' : 'none';
        }

        // Lazy loading content after 2 seconds
        setTimeout(() => {
            const container = document.getElementById('lazy-container');
            container.innerHTML = `
                <h4>🌟 Testimonial Clienti</h4>
                <div style="margin-top: 1rem;">
                    <blockquote style="border-left: 3px solid #667eea; padding-left: 1rem; margin-bottom: 1rem;">
                        <p>"TechNova ha rivoluzionato i nostri processi di customer service. Il chatbot RAG implementato ha ridotto i tempi di risposta del 70%."</p>
                        <cite style="color: #666;">— Laura Bianchi, CTO di RetailGiant S.p.A.</cite>
                    </blockquote>
                    <blockquote style="border-left: 3px solid #667eea; padding-left: 1rem; margin-bottom: 1rem;">
                        <p>"L'accuratezza del sistema di analisi documentale è impressionante. Abbiamo automatizzato l'elaborazione di 10.000 documenti/mese."</p>
                        <cite style="color: #666;">— Dr. Giuseppe Verdi, Direttore Sanitario Ospedale San Raffaele</cite>
                    </blockquote>
                    <blockquote style="border-left: 3px solid #667eea; padding-left: 1rem;">
                        <p>"Il ROI è stato evidente dopo solo 6 mesi. Consigliatissimi per progetti di digital transformation."</p>
                        <cite style="color: #666;">— Antonio Neri, CFO Banca Nazionale</cite>
                    </blockquote>
                </div>
            `;
            container.classList.add('loaded');
        }, 2000);

        // Load more testimonials
        function loadMoreContent() {
            const container = document.getElementById('more-testimonials');
            container.innerHTML = `
                <div style="background: #f0f0f0; padding: 1rem; border-radius: 8px; margin-top: 1rem;">
                    <blockquote style="border-left: 3px solid #764ba2; padding-left: 1rem;">
                        <p>"Abbiamo confrontato 5 vendor diversi. TechNova è risultata l'unica in grado di gestire la complessità dei nostri documenti tecnici."</p>
                        <cite style="color: #666;">— Eng. Sofia Marino, Technical Director EngineeringCorp</cite>
                    </blockquote>
                </div>
            `;
            event.target.style.display = 'none';
        }

        // Expand all accordions on load (per scraper)
        window.addEventListener('load', () => {
            document.querySelectorAll('.accordion-header').forEach(h => {
                h.click();
            });
        });
    </script>
</body>
</html>


--- END OF FILE: index.html ---
----------------------------------------

--- START OF FILE: server.py ---

#!/usr/bin/env python3
"""
Server HTTP semplice per servire il sito di test.
Supporta range requests per i PDF (utile per testing download parziali).
"""

import http.server
import socketserver
import os
from pathlib import Path

PORT = 8000
DIRECTORY = Path(__file__).parent

class TestSiteHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIRECTORY), **kwargs)

    def end_headers(self):
        # CORS headers per permettere richieste da qualsiasi origine
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()

    def do_GET(self):
        # Log delle richieste per debug
        print(f"[REQUEST] {self.command} {self.path}")
        super().do_GET()

    def log_message(self, format, *args):
        # Log colorato
        print(f"\033[94m[SERVER]\033[0m {format % args}")

if __name__ == "__main__":
    os.chdir(DIRECTORY)

    with socketserver.TCPServer(("", PORT), TestSiteHandler) as httpd:
        print(f"\n🚀 TestSite Pro in esecuzione su http://localhost:{PORT}")
        print(f"📁 Directory: {DIRECTORY}")
        print("\nPagine disponibili:")
        print(f"  - http://localhost:{PORT}/")
        print(f"  - http://localhost:{PORT}/tech/stack")
        print(f"  - http://localhost:{PORT}/tech/api")
        print(f"  - http://localhost:{PORT}/resources/blog")
        print(f"  - http://localhost:{PORT}/resources/webinars")
        print("\nPremi Ctrl+C per fermare\n")

        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n\n🛑 Server fermato.")


--- END OF FILE: server.py ---
----------------------------------------

--- START OF FILE: tech/api.html ---

<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <title>API Documentation - TechNova Solutions</title>
    <style>
        body { font-family: Arial, sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; }
        h1 { color: #667eea; }
        code { background: #f4f4f4; padding: 0.2rem 0.4rem; border-radius: 4px; }
        pre { background: #2d2d2d; color: #f8f8f2; padding: 1rem; border-radius: 8px; overflow-x: auto; }
        .endpoint { background: #f0f0f0; padding: 1rem; margin: 1rem 0; border-radius: 8px; border-left: 4px solid #667eea; }
    </style>
</head>
<body>
    <nav><a href="/">← Torna alla Home</a> | <a href="/tech/stack">← Stack Tecnologico</a></nav>
    <h1>📚 API Documentation</h1>
    <p>Base URL: <code>https://api.technova.ai/v1</code></p>

    <h2>Autenticazione</h2>
    <p>Tutte le richieste richiedono un header <code>Authorization: Bearer &lt;token&gt;</code></p>

    <div class="endpoint">
        <h3>POST /chat</h3>
        <p>Invia una query al chatbot RAG</p>
        <pre>{
  "query": "Quali servizi offrite?",
  "session_id": "optional-session-id",
  "context_filter": {"source": "website"}
}</pre>
        <p><strong>Response:</strong></p>
        <pre>{
  "answer": "Offriamo consulenza AI, sviluppo chatbot e automazione RPA...",
  "sources": [
    {"url": "https://...", "title": "Servizi", "score": 0.95}
  ],
  "tokens_used": 342
}</pre>
    </div>

    <div class="endpoint">
        <h3>POST /documents/upload</h3>
        <p>Carica documenti per indicizzazione</p>
        <pre>Content-Type: multipart/form-data

file: &lt;binary&gt;
metadata: {"client_id": "123", "project": "RAG"}</pre>
    </div>

    <div class="endpoint">
        <h3>GET /documents/{id}</h3>
        <p>Recupera informazioni su un documento indicizzato</p>
    </div>

    <h2>Rate Limiting</h2>
    <ul>
        <li>Free tier: 100 richieste/ora</li>
        <li>Pro tier: 10,000 richieste/ora</li>
        <li>Enterprise: illimitato</li>
    </ul>

    <h2>SDK Ufficiali</h2>
    <ul>
        <li>Python: <code>pip install technova-sdk</code></li>
        <li>JavaScript/TypeScript: <code>npm install @technova/sdk</code></li>
        <li>Go: <code>go get github.com/technova/sdk-go</code></li>
    </ul>
</body>
</html>


--- END OF FILE: tech/api.html ---
----------------------------------------

--- START OF FILE: tech/stack.html ---

<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <title>Stack Tecnologico - TechNova Solutions</title>
    <style>
        body { font-family: Arial, sans-serif; max-width: 800px; margin: 2rem auto; padding: 0 1rem; }
        h1 { color: #667eea; }
        .tech-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 1rem; margin: 2rem 0; }
        .tech-item { background: #f5f5f5; padding: 1rem; border-radius: 8px; }
    </style>
</head>
<body>
    <nav><a href="/">← Torna alla Home</a></nav>
    <h1>🔧 Stack Tecnologico</h1>
    <p>TechNova utilizza tecnologie cutting-edge per garantire performance e scalabilità:</p>

    <div class="tech-grid">
        <div class="tech-item">
            <h3>Backend</h3>
            <ul>
                <li>Python 3.11+ con FastAPI</li>
                <li>PostgreSQL 15 con pgvector</li>
                <li>Redis per caching</li>
                <li>Celery per task queue</li>
            </ul>
        </div>
        <div class="tech-item">
            <h3>AI/ML</h3>
            <ul>
                <li>PyTorch 2.0</li>
                <li>Transformers (HuggingFace)</li>
                <li>LangChain & LlamaIndex</li>
                <li>OpenAI API / Anthropic Claude</li>
            </ul>
        </div>
        <div class="tech-item">
            <h3>Infrastruttura</h3>
            <ul>
                <li>Kubernetes su AWS EKS</li>
                <li>Docker containers</li>
                <li>Terraform per IaC</li>
                <li>GitHub Actions CI/CD</li>
            </ul>
        </div>
        <div class="tech-item">
            <h3>Frontend</h3>
            <ul>
                <li>React 18 con TypeScript</li>
                <li>Next.js 14 (App Router)</li>
                <li>Tailwind CSS</li>
                <li>WebSocket per real-time</li>
            </ul>
        </div>
    </div>

    <h2>Architettura RAG</h2>
    <p>Il nostro sistema RAG (Retrieval Augmented Generation) segue questa architettura:</p>
    <ol>
        <li><strong>Document Ingestion:</strong> Parsing di PDF, DOCX, TXT con estrazione strutturata</li>
        <li><strong>Chunking:</strong> Suddivisione in blocchi di 512-1024 token con overlap del 20%</li>
        <li><strong>Embedding:</strong> Vectorizzazione con text-embedding-3-large (OpenAI) o BGE-large</li>
        <li><strong>Vector Store:</strong> Storage in PostgreSQL pgvector con indice HNSW</li>
        <li><strong>Retrieval:</strong> Hybrid search (semantico + BM25) con reranking</li>
        <li><strong>Generation:</strong> Context injection in GPT-4o o Claude 3.5 Sonnet</li>
    </ol>

    <p><strong>Performance:</strong> Latenza media di 800ms per query complesse su knowledge base di 100k documenti.</p>
</body>
</html>


--- END OF FILE: tech/stack.html ---
----------------------------------------

--- START OF FILE: resources/blog.html ---

<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <title>Blog Tecnico - TechNova Solutions</title>
    <style>
        body { font-family: Arial, sans-serif; max-width: 800px; margin: 2rem auto; padding: 0 1rem; }
        article { margin: 2rem 0; padding: 1.5rem; background: #f9f9f9; border-radius: 8px; }
        h1 { color: #667eea; }
        .date { color: #888; font-size: 0.9rem; }
    </style>
</head>
<body>
    <nav><a href="/">← Torna alla Home</a></nav>
    <h1>📝 Blog Tecnico</h1>

    <article>
        <h2>Come ottimizzare un sistema RAG: lezioni apprese da 50+ deployment</h2>
        <p class="date">15 Gennaio 2024</p>
        <p>Dopo aver implementato sistemi RAG per decine di clienti, abbiamo identificato pattern ricorrenti di successo e fallimento. Ecco i 7 principi fondamentali:</p>
        <ol>
            <li><strong>Chunking intelligente:</strong> Non usare sempre la stessa dimensione. Adatta lo splitter al tipo di documento.</li>
            <li><strong>Hybrid search è obbligatoria:</strong> La ricerca semantica da sola non basta. Combina con BM25.</li>
            <li><strong>Reranking:</strong> Usa un modello cross-encoder per riordinare i top-k risultati.</li>
            <li><strong>Query expansion:</strong> Genera sinonimi e varianti della query per migliorare il recall.</li>
            <li><strong>Metadata filtering:</strong> Permetti filtri pre-retrieval per ridurre lo spazio di ricerca.</li>
            <li><strong>Context compression:</strong> Rimuovi informazioni ridondanti prima di inviare al LLM.</li>
            <li><strong>Evaluation continua:</strong> Monitora faithfulness e answer relevance in produzione.</li>
        </ol>
    </article>

    <article>
        <h2>Confronto tra Vector DB: Pinecone vs Weaviate vs pgvector</h2>
        <p class="date">3 Dicembre 2023</p>
        <p>Abbiamo stress-testato le principali soluzioni di vector database con 1M di vettori 1536-dimensionali:</p>
        <table border="1" style="width:100%; margin-top:1rem;">
            <tr><th>Database</th><th>Latency p99</th><th>Throughput</th><th>Costo/Mese</th></tr>
            <tr><td>Pinecone (Serverless)</td><td>45ms</td><td>2k QPS</td><td>$70</td></tr>
            <tr><td>Weaviate Cloud</td><td>62ms</td><td>1.5k QPS</td><td>$120</td></tr>
            <tr><td>pgvector (RDS)</td><td>28ms</td><td>3k QPS</td><td>$45</td></tr>
        </table>
        <p style="margin-top:1rem;">Per workload enterprise consigliamo pgvector con indice HNSW (m=16, ef_construction=128).</p>
    </article>
</body>
</html>


--- END OF FILE: resources/blog.html ---
----------------------------------------

--- START OF FILE: resources/webinars.html ---

<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <title>Webinar Passati - TechNova Solutions</title>
    <style>
        body { font-family: Arial, sans-serif; max-width: 800px; margin: 2rem auto; padding: 0 1rem; }
        .webinar { border: 1px solid #ddd; padding: 1.5rem; margin: 1rem 0; border-radius: 8px; }
        h1 { color: #667eea; }
        .tag { background: #667eea; color: white; padding: 0.2rem 0.5rem; border-radius: 4px; font-size: 0.8rem; }
    </style>
</head>
<body>
    <nav><a href="/">← Torna alla Home</a></nav>
    <h1>🎥 Webinar Passati</h1>
    <p>Registrazioni disponibili per i clienti registrati.</p>

    <div class="webinar">
        <span class="tag">AI Generativa</span>
        <h2>Introduzione ai Large Language Models per il Business</h2>
        <p><strong>Data:</strong> 20 Novembre 2023</p>
        <p><strong>Speaker:</strong> Dr. Marco Rossi, CEO TechNova</p>
        <p>Panoramica su GPT-4, Claude, Llama 2: capacità, limiti, casi d'uso concreti. Durata: 90 minuti.</p>
    </div>

    <div class="webinar">
        <span class="tag">Tecnico</span>
        <h2>Costruire un RAG Production-Ready</h2>
        <p><strong>Data:</strong> 15 Dicembre 2023</p>
        <p><strong>Speaker:</strong> Eng. Laura Bianchi, Lead AI Engineer</p>
        <p>Deep dive tecnico su architettura, chunking, embedding, retrieval e evaluation. Live coding incluso.</p>
    </div>

    <div class="webinar">
        <span class="tag">Case Study</span>
        <h2>Come Banca Nazionale ha automatizzato il Customer Service</h2>
        <p><strong>Data:</strong> 10 Gennaio 2024</p>
        <p><strong>Speaker:</strong> Antonio Neri (CFO Banca Nazionale) + Dr. Rossi</p>
        <p>Dal progetto pilota al rollout nazionale: sfide, soluzioni, risultati quantitativi.</p>
    </div>
</body>
</html>


--- END OF FILE: resources/webinars.html ---
----------------------------------------

