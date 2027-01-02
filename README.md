# QuotiCosmo

Pubblicazione programmata di [@quoticosmo](https://www.instagram.com/quoticosmo/) con GitHub Actions.
Il repository è pubblico: qui non va mai scritto il token, che vive solo nel secret `IG_TOKEN`.

**Stato: attiva** dal 1 gennaio 2027. Escono solo i contenuti approvati da Federico.

## Come funziona

- `calendario.json`: le uscite, in ora italiana. Esce solo ciò che ha `"approvato": true`.
- `contenuti/<nome>/`: i file e `post.json`.
- `registro/<nome>.json`: cosa è successo a ogni contenuto. Lo scrive il flusso, non va modificato a mano.
- `strumenti/pubblica.py`: ogni 15 minuti, dalla mattina alla sera, pubblica al massimo un contenuto arrivato a scadenza, ad almeno 60 minuti dal precedente. Le pianificazioni di GitHub partono anche con ore di ritardo, quindi fanno solo da riserva.
- `Sveglia`: ogni 30 minuti controlla il calendario e avvia la pubblicazione all'ora esatta. Usa il timer dell'ambiente `attesa` (Settings > Environments, Wait timer 30). Se si ferma, avviarla a mano da Actions.

Esempio di `post.json`:

```json
{
  "tipo": "carosello",
  "media": ["pagina-1.jpg", "pagina-2.jpg"],
  "testi_alternativi": ["Descrizione della pagina 1", "Descrizione della pagina 2"],
  "didascalia": "Testo completo con hashtag",
  "generato_con_ia": false
}
```

Per un reel: `"tipo": "reel"`, `"media": ["video.mp4"]` e, per la copertina, `"copertina": "copertina.jpg"` oppure `"copertina_ms"` (un fotogramma del video).
Immagini JPEG da 320 a 1440 px di larghezza, tra 4:5 e 1,91:1, massimo 8 MB. Video MP4 H.264 con audio AAC, massimo 95 MB.
`generato_con_ia` a `true` aggiunge l'etichetta IA di Instagram.

Per aggiungere un contenuto approvato alla prima uscita libera: `python3 strumenti/aggiungi.py <cartella>`.
Per cambiare video o immagini prima dell'uscita, senza toccare didascalia e data: `python3 strumenti/aggiungi.py --sostituisci <cartella>`.
Prima di caricare qualcosa: `python3 strumenti/controlla.py` e `python3 -m unittest discover -s test`.

## Attivare, fermare, riprendere

- **Attivare:** togliere il commento a `schedule` in `.github/workflows/pubblica.yml` e mettere `"attiva": true` nel calendario. Prima aggiornare le date: le uscite già scadute partirebbero subito, una ogni 60 minuti.
- **Fermare:** mettere `"attiva": false` e commentare `schedule`.
- **`registro/PAUSA.txt`:** compare da solo se Instagram rifiuta il token o limita l'account. Risolvere la causa, poi cancellarlo.
- **Stato `da_controllare`:** guardare prima il profilo. Se il post non c'è, cancellare la voce dal registro per riprovare; se c'è, correggere lo stato in `pubblicato`.

`Prova senza pubblicare` verifica token, permessi e caricamenti con file neutri: prepara i contenuti ma non li mette online.

I commenti non ricevono mai risposta.
