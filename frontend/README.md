# TradeGuard AI frontend

Use Node.js 22.12 or newer. From this directory, run:

```sh
npm ci
npm run dev
```

Open `http://localhost:5173`. The app uses `http://127.0.0.1:8000` by default. Set `VITE_API_BASE_URL` in `.env.local` to use another FastAPI instance. Use `npm run build` to type-check and generate `dist/`.

The workspace uses the live API. If the backend is unavailable, audits and repository searches show an error instead of a sample result.

The protected filing view projects the effect of applying the suggested fixes. Live PDFs and release status come from the backend. The XportPRO action previews and copies JSON. It does not send data to an ERP. Triage choices apply to the open report. Voice readout and question matching use browser speech APIs where available.

When embedding the production build, allow the app's served origin in FastAPI CORS and configure an HTTPS API URL for an HTTPS deployment. Clipboard and microphone availability depend on browser permissions and the iframe's Permissions Policy.
