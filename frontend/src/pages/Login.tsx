import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorMessage, errorReasons } from "../api";
import type { Reason } from "../types";
import {
  Button,
  Card,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  SuccessBanner,
} from "../components/ui";

interface TokenResponse {
  access_token: string;
  token_type: string;
  role: string;
  name: string;
  email: string;
}

interface Me {
  id: number;
  email: string;
  name: string;
  role: string;
  department_id?: number | null;
  is_active: boolean;
}

export function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState(localStorage.getItem("last_email") ?? "");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [reasons, setReasons] = useState<Reason[]>([]);
  const [me, setMe] = useState<Me | null>(null);

  const token = localStorage.getItem("token");

  useEffect(() => {
    if (!token) return;
    api
      .get<Me>("/auth/me")
      .then(setMe)
      .catch(() => {
        localStorage.removeItem("token");
      });
  }, [token]);

  const login = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setReasons([]);
    try {
      const response = await api.post<TokenResponse>("/auth/login", { email, password });
      localStorage.setItem("token", response.access_token);
      localStorage.setItem("last_email", email);
      setMe({
        id: 0,
        email: response.email,
        name: response.name,
        role: response.role,
        is_active: true,
      });
      setPassword("");
    } catch (err) {
      setError(err);
      setReasons(errorReasons(err));
    } finally {
      setBusy(false);
    }
  };

  const logout = () => {
    localStorage.removeItem("token");
    setMe(null);
  };

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader
        title="Sign in"
        description="JWT authentication with Admin / HOD / Teacher roles. Set REQUIRE_AUTH=true in the backend to protect every domain endpoint with these tokens."
      />

      <div className="space-y-5">
        {me ? (
          <Card title="Signed in">
            <div className="space-y-4">
              <SuccessBanner>
                <span className="font-semibold">{me.name}</span> · {me.email} ·{" "}
                <span className="font-semibold uppercase">{me.role}</span>
              </SuccessBanner>
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => navigate("/")} variant="secondary">
                  Back to data
                </Button>
                <Button onClick={logout} variant="danger">
                  Sign out
                </Button>
              </div>
            </div>
          </Card>
        ) : (
          <Card title="Credentials">
            <form onSubmit={login} className="space-y-4">
              <Field label="Email">
                <Input
                  type="email"
                  autoComplete="username"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="admin@example.edu"
                  required
                />
              </Field>
              <Field label="Password">
                <Input
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                />
              </Field>
              <Button type="submit" loading={busy} className="w-full">
                Sign in
              </Button>
              <div>
                <ErrorBanner error={error} reasons={reasons} onDismiss={() => setError(null)} />
              </div>
              <p className="text-[11px] leading-relaxed text-slate-400">
                The demo seed creates an admin from <code>DEMO_ADMIN_EMAIL</code> /{" "}
                <code>DEMO_ADMIN_PASSWORD</code> (default <code>admin@example.edu</code> /{" "}
                <code>admin12345</code>). Change these before deploying.
              </p>
            </form>
          </Card>
        )}

        <Card title="Role model" subtitle="Enforced server-side when REQUIRE_AUTH=true">
          <ul className="space-y-2 text-sm text-slate-600">
            <li>
              <span className="font-semibold text-slate-800">Admin</span> — full access, user
              management, all CRUD and generation.
            </li>
            <li>
              <span className="font-semibold text-slate-800">HOD</span> — read/write domain data,
              but no seed reset, user administration or deletes.
            </li>
            <li>
              <span className="font-semibold text-slate-800">Teacher</span> — read-only access plus
              their own profile.
            </li>
          </ul>
          <p className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
            The prototype ships with <code>REQUIRE_AUTH=false</code> so the reviewer can explore the
            API immediately. Flip the env var to exercise the full permission matrix.
          </p>
        </Card>
      </div>
    </div>
  );
}
