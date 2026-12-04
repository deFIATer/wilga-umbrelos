# Wilga TTS dla umbrelOS (N100 / Home Assistant)

Kompletny pakiet aplikacji **Wilga TTS** (`lion-ai/wilga`) przygotowany pod **umbrelOS**:
- **Frontend WWW** (port `8000` w kontenerze, wystawiony przez `app_proxy` w umbrelOS na `8080`),
- **HTTP API** (`/api/tts` GET i POST, `/api/voices`, `/health`),
- **Serwer Wyoming TTS** (port `10200` — natywna integracja z Home Assistant Voice / Assist / ESPHome).

Modele `pl` i `en` są pobierane podczas budowania obrazu Dockera, więc kontener działa od razu offline.

---

## Credits

- **Autor modelu Wilga:** [Alex Obuchowski](https://x.com/AlexObuchowski) ([wpis na X](https://x.com/AlexObuchowski/status/2128834244738789725))
- **Repozytorium modelu:** [huggingface.co/lion-ai/wilga](https://huggingface.co/lion-ai/wilga)

---

## 1. Test lokalny na Macu (bez Dockera)

```bash
~/wilga-umbrel/.venv/bin/python ~/wilga-umbrel/app/server.py
```

Następnie otwórz w przeglądarce: `http://localhost:8000`.

## 2. Test lokalny w Dockerze

Uruchom Docker Desktop i wykonaj:

```bash
docker compose -f docker-compose.local.yml up --build
```

- Panel WWW: `http://localhost:8000`
- Serwer Wyoming: `localhost:10200`

## 3. Publikacja obrazu pod Intel N100 (`linux/amd64`)

```bash
cd app
docker buildx build --platform linux/amd64 -t ghcr.io/defiater/wilga-tts:1.0.0 --push .
```

## 4. Instalacja w umbrelOS (Community App Store)

1. W panelu **umbrelOS → App Store → Community App Store** wklej URL tego repozytorium:
   `https://github.com/deFIATer/wilga-umbrelos`
2. Zainstaluj **Wilga TTS**.

## 5. Podpięcie do Home Assistanta

1. W Home Assistantcie wejdź w **Ustawienia → Urządzenia oraz usługi → Dodaj integrację → Wyoming Protocol**.
2. Podaj adres IP swojego serwera z umbrelOS oraz port **`10200`**.
3. Wybierz Wilgę jako silnik **Text-to-speech** w swoim asystencie głosowym lub używaj jej w automatyzacjach (`tts.speak`).
