import { useEffect, useState } from "react";
import { ApiError, api, type Me, query } from "../api";
import { Field, Problem, useAction } from "../parts";

type Step = "in" | "up" | "confirm" | "forgot" | "reset";

const TITLES: Record<Step, string> = {
  in: "Sign in",
  up: "Create an account",
  confirm: "Enter your code",
  forgot: "Reset your password",
  reset: "Choose a new password",
};

const NAME_RULE = /^[a-z0-9._]{3,20}$/;

export function Account({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [step, setStep] = useState<Step>("in");
  const [username, setUsername] = useState("");
  const [notice, setNotice] = useState("");

  function move(next: Step, message = "") {
    setStep(next);
    setNotice(message);
  }

  return (
    <div className="account">
      <div className="intro">
        <h1>Is this charge really yours?</h1>
        <p>
          Enter a card charge and see how it compares with the cardholder's past spending. The demo
          looks for signs of fraud, shows how exposed the bank would be, and catches tips that look
          like a mistake.
        </p>
      </div>
      <section className="card">
        <h2>{TITLES[step]}</h2>
        {notice && (
          <p className="note" role="status">
            {notice}
          </p>
        )}
        {step === "in" && (
          <>
            <SignIn
              username={username}
              onSignedIn={onSignedIn}
              onUnconfirmed={(name) => {
                setUsername(name);
                move("confirm");
              }}
            />
            <div className="choices">
              <button type="button" className="link" onClick={() => move("up")}>
                Create an account
              </button>
              <button type="button" className="link" onClick={() => move("forgot")}>
                Forgot your password?
              </button>
            </div>
          </>
        )}
        {step === "up" && (
          <SignUp
            onDone={(name) => {
              setUsername(name);
              move("confirm");
            }}
          />
        )}
        {step === "confirm" && (
          <Confirm username={username} onDone={() => move("in", "Account ready. Please sign in.")} />
        )}
        {step === "forgot" && (
          <Forgot
            username={username}
            onDone={(name) => {
              setUsername(name);
              move("reset");
            }}
          />
        )}
        {step === "reset" && (
          <Reset
            username={username}
            onDone={() => move("in", "Password changed. Please sign in.")}
          />
        )}
        {step !== "in" && (
          <div className="choices">
            <button type="button" className="link" onClick={() => move("in")}>
              Back to sign in
            </button>
          </div>
        )}
      </section>
    </div>
  );
}

export function SignIn(props: {
  username: string;
  onSignedIn: (me: Me) => void;
  onUnconfirmed?: (username: string) => void;
}) {
  const [username, setUsername] = useState(props.username);
  const [password, setPassword] = useState("");
  const { busy, error, onSubmit } = useAction();

  async function send() {
    try {
      props.onSignedIn(await api<Me>("/auth/login", { json: { username, password } }));
    } catch (problem) {
      setPassword("");
      if (problem instanceof ApiError && problem.status === 403 && props.onUnconfirmed) {
        props.onUnconfirmed(username.trim().toLowerCase());
        return;
      }
      throw problem;
    }
  }

  return (
    <form onSubmit={onSubmit(send)}>
      <Field label="Username">
        {(field) => (
          <input
            {...field}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
          />
        )}
      </Field>
      <PasswordField label="Password" value={password} onChange={setPassword} />
      {error && (
        <p className="problem" role="alert">
          {error.message}
        </p>
      )}
      <button disabled={busy}>{busy ? "Signing in" : "Sign in"}</button>
    </form>
  );
}

function PasswordField(props: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  isNew?: boolean;
  error?: string;
}) {
  return (
    <Field
      label={props.label}
      hint={props.isNew && "At least 10 characters."}
      error={props.error}
    >
      {(field) => (
        <input
          {...field}
          type="password"
          value={props.value}
          onChange={(e) => props.onChange(e.target.value)}
          autoComplete={props.isNew ? "new-password" : "current-password"}
          minLength={props.isNew ? 10 : undefined}
          maxLength={128}
          required
        />
      )}
    </Field>
  );
}

function SignUp({ onDone }: { onDone: (username: string) => void }) {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, onSubmit } = useAction();
  const name = username.trim().toLowerCase();
  const available = useAvailable(name);
  const badName = name.length >= 3 && !NAME_RULE.test(name);

  return (
    <form
      onSubmit={onSubmit(async () => {
        await api("/auth/signup", { json: { username: name, email, password } });
        onDone(name);
      })}
    >
      <Field
        label="Username"
        hint={
          <span role="status">
            {available === true && `${name} is available.`}
            {available === undefined && "3 to 20 letters, digits, dots or underscores."}
          </span>
        }
        error={
          available === false
            ? "That username is taken."
            : badName
              ? "Use only letters, digits, dots and underscores."
              : error?.fields.username
        }
      >
        {(field) => (
          <input
            {...field}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            minLength={3}
            maxLength={20}
            required
          />
        )}
      </Field>
      <Field
        label="Email"
        hint="For your sign-up code and password resets."
        error={error?.fields.email && "Enter a valid email address."}
      >
        {(field) => (
          <input
            {...field}
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
            required
          />
        )}
      </Field>
      <PasswordField
        label="Password"
        value={password}
        onChange={setPassword}
        isNew
        error={error?.fields.password && "Use 10 to 128 characters."}
      />
      <Problem error={error} />
      <button disabled={busy || available === false || badName}>
        {busy ? "Creating" : "Create account"}
      </button>
    </form>
  );
}

/** Ask the server after a pause in typing. Undefined while unknown. */
function useAvailable(name: string): boolean | undefined {
  const [answer, setAnswer] = useState<{ name: string; available: boolean }>();
  useEffect(() => {
    if (!NAME_RULE.test(name)) return;
    const request = new AbortController();
    const timer = setTimeout(() => {
      api<{ available: boolean }>(`/auth/username-available${query({ username: name })}`, {
        signal: request.signal,
      })
        .then(({ available }) => setAnswer({ name, available }))
        // Only a hint. Creating the account gives the final answer.
        .catch(() => {});
    }, 400);
    return () => {
      clearTimeout(timer);
      request.abort();
    };
  }, [name]);
  return answer?.name === name ? answer.available : undefined;
}

function CodeField(props: { value: string; onChange: (value: string) => void; error?: string }) {
  return (
    <Field
      label="6-digit code"
      hint="Sent by email. When running on your own computer, find it with: make logs"
      error={props.error}
    >
      {(field) => (
        <input
          {...field}
          value={props.value}
          onChange={(e) => props.onChange(e.target.value.replace(/\D/g, ""))}
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]{6}"
          maxLength={6}
          required
        />
      )}
    </Field>
  );
}

function Confirm({ username, onDone }: { username: string; onDone: () => void }) {
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, error, onSubmit, run } = useAction();
  return (
    <form
      onSubmit={onSubmit(async () => {
        await api("/auth/confirm", { json: { username, code } });
        onDone();
      })}
    >
      <CodeField value={code} onChange={setCode} />
      {sent && (
        <p className="note" role="status">
          A new code is on its way. Earlier codes no longer work.
        </p>
      )}
      <Problem error={error} />
      <button disabled={busy}>Confirm</button>
      <button
        type="button"
        className="link"
        disabled={busy}
        onClick={() =>
          run(async () => {
            await api("/auth/forgot", { json: { username } });
            setSent(true);
          })
        }
      >
        Send a new code
      </button>
    </form>
  );
}

function Forgot(props: { username: string; onDone: (username: string) => void }) {
  const [username, setUsername] = useState(props.username);
  const { busy, error, onSubmit } = useAction();
  return (
    <form
      onSubmit={onSubmit(async () => {
        const name = username.trim().toLowerCase();
        await api("/auth/forgot", { json: { username: name } });
        props.onDone(name);
      })}
    >
      <Field
        label="Username"
        hint="If the account exists, we send it a code."
        error={error?.fields.username}
      >
        {(field) => (
          <input
            {...field}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
          />
        )}
      </Field>
      <Problem error={error} />
      <button disabled={busy}>Send code</button>
    </form>
  );
}

function Reset({ username, onDone }: { username: string; onDone: () => void }) {
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, onSubmit } = useAction();
  return (
    <form
      onSubmit={onSubmit(async () => {
        await api("/auth/reset", { json: { username, code, password } });
        onDone();
      })}
    >
      <CodeField value={code} onChange={setCode} />
      <PasswordField
        label="New password"
        value={password}
        onChange={setPassword}
        isNew
        error={error?.fields.password && "Use 10 to 128 characters."}
      />
      <Problem error={error} />
      <button disabled={busy}>Change password</button>
    </form>
  );
}
