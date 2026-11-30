# ORB paper bot

Bot di day trading **solo su conto demo** (Alpaca paper). Gira gratis su GitHub Actions, senza server.

Strategia: *opening range breakout*, la stessa di `day-trader-skill` (scanner → entry → exit → budget → risk), ma completamente automatica.

1. Range di apertura: massimo e minimo dalle 9:30 alle 9:45 di New York.
2. Ingresso: la prima candela da 5 minuti che chiude sopra il massimo del range (fino alle 11:30).
3. Stop a metà del range, obiettivo pari al rischio (1:1). Lo stop e l'obiettivo stanno sui server di Alpaca (ordine *bracket*).
4. Rischio per operazione: 0,5% del capitale, con una posizione al massimo pari al 50% del capitale (`max_position_pct`; fino a novembre 2026 era il 20%, e il rischio reale era circa lo 0,2%). Massimo 3 operazioni al giorno. Stop agli ingressi se la giornata perde il 2%.
5. Tutto chiuso 10 minuti prima della chiusura.
6. **Filtro Time Machine** (come `trader-timemachine`): prima di entrare simula 10.000 volte il resto della giornata, pescando le candele da 5 minuti del titolo alla stessa ora negli ultimi 59 giorni, e riapplica la regola a quei 59 giorni veri. Entra solo se P(obiettivo) − P(stop) ≥ 10 punti (`tm_min_edge`). Per spegnere il filtro: `"tm_filter": false`.

Ogni breakout, preso o scartato, finisce in `journal/signals.csv`. A fine giornata il bot calcola come sarebbe andato, e il report mostra se il filtro aiuta davvero.

Varianti registrate **solo in teoria** (nessun ordine), per decidere fra qualche mese con i dati:

- `r_15`, `r_20`: esito dello stesso segnale con obiettivo a 1,5R e 2R.
- `side = short`, decisione `teorico_short`: rottura sotto il minimo del range, stop a metà range, obiettivo 1R.
- `spy_ok`: 1 se SPY, al momento del segnale, è sopra il massimo del suo range di apertura.
- `rvol`: volume della candela di rottura diviso il volume medio della stessa fascia oraria negli ultimi 59 giorni.
- `scartato_limite`: breakout arrivati dopo aver raggiunto le 3 operazioni o il limite di perdita (prima andavano persi).

Si cambia tutto in `config.json`.

## Quando gira (ora di Lisbona/Londra)

| | con ora legale USA | senza (da novembre a marzo) |
|---|---|---|
| Apertura NY | 13:30 | 14:30 |
| Ingressi | 13:45 – 15:30 | 14:45 – 16:30 |
| Chiusura posizioni | 19:50 | 20:50 |

### Attenzione agli orari dei job

Nel novembre 2026 i cron di GitHub sono partiti ogni giorno con 6-14 ore di ritardo, a borsa chiusa, e il bot ha girato solo grazie agli avvii manuali (`workflow_dispatch`) delle 14:35 e 17:40 UTC. Se usi un servizio esterno per farli partire, imposta il mattino alle **13:30 UTC tutto l'anno**: il bot aspetta da solo le 9:45 di New York. Alle 14:35 UTC, con l'ora legale USA (da metà marzo a inizio novembre), il bot partirebbe alle 10:35 di New York e perderebbe quasi tutti i breakout.

## Setup

1. **Settings → Secrets and variables → Actions → New repository secret**. Crea due secret:
   - `ALPACA_API_KEY` = la *API Key ID* del paper trading
   - `ALPACA_SECRET_KEY` = la *Secret Key* del paper trading
2. **Actions** → se richiesto, abilita i workflow.
3. **Actions → "0 - Verifica collegamento" → Run workflow**. Se diventa verde, è tutto collegato.

Da lì in poi parte da solo ogni giorno di borsa. I risultati sono in [`journal/REPORT.md`](journal/REPORT.md).

## File

- `bot/strategy.py`: la strategia (solo calcoli)
- `bot/timemachine.py`: simulazioni e controllo storico
- `bot/alpaca.py`: collegamento ad Alpaca. L'indirizzo del conto **paper** è fisso nel codice
- `bot/main.py`: i comandi `check`, `morning`, `flatten`, `report`
- `journal/`: ordini, esecuzioni, capitale giornaliero, report

## Limiti

- I dati gratuiti di Alpaca vengono dal feed IEX: prezzi reali, ma una piccola parte dei volumi.
- GitHub può far partire i job in ritardo. Per questo ogni job parte con anticipo e ha una riserva. Se un ingresso salta, si perde solo quel giorno.
- È una simulazione. I risultati del conto demo non tengono conto di slippage realistico né delle tasse.

Non è un consiglio finanziario.
