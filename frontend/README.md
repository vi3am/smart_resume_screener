# Smart Resume Screener — Frontend

React 19 + Vite + Tailwind CSS v4 frontend for the Smart Resume Screener platform.

## Scripts

```bash
npm ci          # Install locked dependencies
npm run dev     # Start Vite development server with /api proxy
npm run lint    # Run ESLint
npm test        # Run pure-JavaScript Node.js unit tests
npm run build   # Build production bundle
```

## Architecture Overview (Step 6B Foundation)

- `src/styles/tokens.css`, `src/index.css` — **Editorial Precision Workspace** design tokens and Tailwind v4 theme integration.
- `src/api/` — Centralized Axios client (`/api` prefix, `withCredentials: true`), in-memory access token store (no `localStorage`/`sessionStorage`), single-flight refresh coordinator, FastAPI 422/string error extractor, and verified organization-header routing.
- `src/context/` — `AuthContext` (bootstrap via `POST /api/auth/refresh` + `GET /api/auth/me`, login, register, logout, inactive-account handling) and `OrganizationContext` (explicit membership-verified selection, zero-org support, 409 suspension tracking).
- `src/components/guards/` — `ProtectedRoute`, `OrgRequiredRoute`, and `PlatformAdminRoute` (`user.is_platform_admin === true`).
- `src/components/layout/` — Responsive desktop sidebar, mobile navigation drawer, organization switcher, global notice banners, and error boundary.
- `src/pages/` — Auth pages (`/login`, `/register`), zero-org onboarding (`/onboarding`), explicit org selector (`/select-organization`), foundational workspace/admin placeholders, and `NotFoundPage`.

## Refresh-Cookie Proxy Requirement (Dev & Production)

The FastAPI backend issues the HttpOnly, `SameSite=Strict` refresh cookie `refresh_token` with `Path=/auth`. Because the frontend calls all backend routes through the same-origin `/api/*` prefix (e.g., `POST /api/auth/refresh`), the reverse proxy **must rewrite the cookie path** from `/auth` to `/api/auth`.

### Development (Vite)

Configured in `vite.config.js`:

```js
proxy: {
  "/api": {
    target: "http://localhost:8000",
    changeOrigin: true,
    rewrite: (path) => path.replace(/^\/api/, ""),
    cookiePathRewrite: {
      "/auth": "/api/auth",
    },
  },
}
```

### Production Reverse Proxy Requirement

When deploying behind Nginx, Caddy, or Traefik with `/api/*` stripped to backend `/*`:

- **Same-origin serving:** Serve the SPA and `/api/*` from the same origin so `SameSite=Strict` cookies are sent on `POST /api/auth/refresh` and `POST /api/auth/logout`.
- **HTTPS required:** With backend `DEBUG=false`, `refresh_token` carries the `Secure` attribute and requires TLS termination.
- **Cookie path rewrite:** Rewrite backend `Path=/auth` to `Path=/api/auth` on `Set-Cookie` headers.

Example Nginx snippet:

```nginx
location /api/ {
    proxy_pass http://backend:8000/;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_cookie_path /auth /api/auth;
}
```

Example Traefik / Caddy note: configure header/cookie path rewriting so `Set-Cookie: refresh_token=...; Path=/auth` is emitted to browsers as `Path=/api/auth`, or mount the backend API under `/api` directly so backend cookie paths match browser request paths without rewriting.
