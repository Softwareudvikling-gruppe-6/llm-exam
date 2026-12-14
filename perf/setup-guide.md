# Performance-tests

Stress-, load- og spike-test af Danish film Q&A med Locust.

Alle kommandoer køres fra repoets rod.

## 1. Krav og installation

Du skal have Docker og Python. Installér Locust:

```bash
pip install locust==2.48.0
```

## 2. Opsætning

Kopiér `.env.example` til `.env`:

```bash
cp .env.example .env
```

Udfyld `.env`. Filen kommer aldrig med i git.

| Variabel | Indhold |
|---|---|
| `LLM_MODEL` | Model-id fra https://openrouter.ai/models |
| `LLM_API_KEY` | Din OpenRouter-API-nøgle |
| `LLM_MAX_TOKENS` | Valgfri grænse for tokens pr. svar (tom = ingen grænse) |

`LLM_TEMP` sættes på kommandolinjen. Testene køres med `LLM_TEMP=0`.

## 3. Start appen og lav warm-up

```bash
LLM_TEMP=0 docker compose -f docker-compose.openrouter.yml up --build -d
```

Testene bruger testbrugeren fra `perf/locustfile.py`. Opret den og send warm-up-spørgsmålet:

```bash
curl -s localhost:8000/signup -H 'Content-Type: application/json' -d '{"username":"locust_perf","password":"locust-perf-password"}'
curl -s -c /tmp/perf-cookie.txt localhost:8000/login -H 'Content-Type: application/json' -d '{"username":"locust_perf","password":"locust-perf-password"}'
curl -N -b /tmp/perf-cookie.txt localhost:8000/ask -H 'Content-Type: application/json' -d '{"question":"Who directed Gæsten (2026)?","notes":true}'
```

Første start henter embedding-modellen. Første RAG-kald bygger indekset, så vent, til curl-svaret er færdigt. Send `/ask`-kaldet igen før hver test. Signup giver en fejl, hvis brugeren allerede findes. Det er fint.

## 4. Hurtig prøve (1 minut, 2 brugere)

```bash
mkdir -p perf/results/prove
locust -f perf/locustfile.py --host http://localhost:8000 --autostart -u 2 -r 1 -t 1m --csv perf/results/prove/prove
```

Dashboardet åbner også her på http://localhost:8089, og testen starter af sig selv. Locust stopper testen efter 1 minut. Tryk derefter Ctrl+C i terminalen.

Virker den, kan testene køres.

## 5. De seks tests

Hver test åbner Locusts dashboard på http://localhost:8089, og testen starter af sig selv. Du skal ikke taste noget. Følg graferne under fanen **Charts**. Når testen er færdig, tryk Ctrl+C i terminalen. Så skrives CSV-filerne.

Kør testene i denne rækkefølge, én kommando ad gangen. Locust opretter ikke mappen selv, så hver test har sin `mkdir -p` lige før. Hver profil bestemmer selv, hvor længe testen varer.

Baseline (3 minutter, 1 bruger):

```bash
mkdir -p perf/results/baseline
locust -f perf/locustfile.py,perf/shapes/baseline.py --host http://localhost:8000 --autostart --csv perf/results/baseline/baseline
```

Stress (12 trin à 2 minutter):

```bash
mkdir -p perf/results/stress
locust -f perf/locustfile.py,perf/shapes/stress.py --host http://localhost:8000 --autostart --csv perf/results/stress/stress
```

Find N i stresstestens resultat (se "Sådan finder du N" nedenfor). I de næste fire kommandoer skal du erstatte `<N>` med tallet, fx `STRESS_LIMIT=50`. Kommandoen virker ikke med `<N>` stående.

Load low, average og high (hver 12 minutter):

```bash
mkdir -p perf/results/load-low
STRESS_LIMIT=<N> LOAD_LEVEL=low locust -f perf/locustfile.py,perf/shapes/load.py --host http://localhost:8000 --autostart --csv perf/results/load-low/load-low
```

```bash
mkdir -p perf/results/load-average
STRESS_LIMIT=<N> LOAD_LEVEL=average locust -f perf/locustfile.py,perf/shapes/load.py --host http://localhost:8000 --autostart --csv perf/results/load-average/load-average
```

```bash
mkdir -p perf/results/load-high
STRESS_LIMIT=<N> LOAD_LEVEL=high locust -f perf/locustfile.py,perf/shapes/load.py --host http://localhost:8000 --autostart --csv perf/results/load-high/load-high
```

Spike (9 minutter):

```bash
mkdir -p perf/results/spike
STRESS_LIMIT=<N> locust -f perf/locustfile.py,perf/shapes/spike.py --host http://localhost:8000 --autostart --csv perf/results/spike/spike --csv-full-history
```

Kør testene igen, og filerne i `perf/results/` bliver overskrevet.

### Sådan finder du N

N er grænsen fra stresstesten. Åbn `perf/results/stress/stress_steps.csv`. Der er én række pr. trin. N er `users` i det sidste trin med `meets_criteria = True` før det første trin med `False`. Erstat `<N>` med det tal.

Et trin opfylder kravene, når alle fire værdier ligger under grænsen. Grænserne står i `perf/phases.py`:

| Kolonne | Krav |
|---|---|
| `fail_rate_pct` | fejlrate under 1 % |
| `get_p95_ms` | `GET /` p95 under 1 sekund |
| `ttft_p95_ms` | `/ask` tid til første tekst p95 under 5 sekunder |
| `ask_full_p95_ms` | `/ask` fuldt svar p95 under 30 sekunder |

Et tomt felt betyder, at intet blev målt i trinnet, og det tæller ikke som brudt.

## 6. Læs resultaterne

Hver test skriver Locusts CSV-filer (`_stats.csv`, `_stats_history.csv`, `_failures.csv`, `_exceptions.csv`) og `_ttft.csv` (tid til første tekst pr. lykket svar). Desuden:

- **Stress:** `stress_steps.csv`, én række pr. trin (se ovenfor).
- **Load:** `<test>_phases.csv` med `ramp-up`, `stable` og `ramp-down`. Testen vurderes på `stable`.
- **Spike:** `spike_phases.csv` med `before`, `spike` og `recovery`.

## 7. BDD-scenariet for NFR-02

`tests/features/quality.feature` har ét scenarie med tagget `@performance`: 150 brugere stiller hver ét spørgsmål samtidig. CI springer det over, så det køres kun, når du selv starter det.

Start appen (kommandoen i trin 3). Kør derefter:

```bash
pip install -r requirements.txt
pytest tests/test_bdd.py -m performance
```

Scenariet laver selv warm-up: det opretter testbrugeren og stiller ét spørgsmål med noter, så indekset er bygget, før de 150 brugere starter. Derefter stiller de 150 brugere hver ét spørgsmål fra `perf/questions.csv` mod `TEST_API_URL` (standard `http://localhost:8000`). Det tager højst et par minutter.

### I GitHub Actions

Åbn **Actions**, vælg **Performance**, og tryk **Run workflow**. Jobbet venter derefter på godkendelse: tryk **Review deployments**, vælg `performance`, og tryk **Approve and deploy**.

Jobbet venter kun, fordi environmentet `performance` har **Required reviewers** (Settings → Environments). Uden den regel kører jobbet af sig selv ved hvert push.

Jobbet kører én kommando: `docker compose -f docker-compose.ci.yml run --rm tests pytest tests/test_bdd.py -m performance`. Den starter CPU-modellen fra CI og appen og kører scenariet. Samme kommando virker lokalt.

Søgedatabasen gemmes i mappen `store/`. Dagens første kørsel laver den, og det tager ca. 16 minutter. Senere kørsler samme dag genbruger den og starter med det samme. Næste dag laves den igen. Lokalt: slet `store/` for at lave den igen.

CPU-modellen svarer på ét spørgsmål ad gangen og kan ikke betjene 150 brugere. Derfor fejler scenariet i dette job på kravene.
