import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, type Me, type Reference, whenSignedOut } from "./api";
import { Account, SignIn } from "./pages/Account";
import { Case } from "./pages/Case";
import { CheckCharge } from "./pages/CheckCharge";
import { HomePlace } from "./pages/HomePlace";
import { Queue } from "./pages/Queue";
import { Transactions } from "./pages/Transactions";
import { Disclaimer, Problem, SIGNED_IN, useLoad } from "./parts";
import { go, Link, usePath } from "./router";

type Session = { state: "checking" } | { state: "asleep" } | { state: "out" } | { state: "in"; me: Me };

const RETRY_MS = 15_000;

export function App() {
  const [session, setSession] = useState<Session>({ state: "checking" });
  const [expired, setExpired] = useState(false);

  const check = useCallback(async () => {
    try {
      setSession({ state: "in", me: await api<Me>("/me") });
    } catch (error) {
      const signedOut = error instanceof ApiError && !error.asleep;
      setSession({ state: signedOut ? "out" : "asleep" });
    }
  }, []);

  useEffect(() => void check(), [check]);
  useEffect(() => {
    if (session.state !== "asleep") return;
    const timer = setInterval(check, RETRY_MS);
    return () => clearInterval(timer);
  }, [session.state, check]);
  useEffect(() => {
    whenSignedOut(() => setExpired(true));
  }, []);

  function signedIn(me: Me) {
    setExpired(false);
    // Someone else signing in must not land on the last person's page.
    if (session.state === "in" && session.me.username !== me.username) go("/");
    setSession({ state: "in", me });
    window.dispatchEvent(new Event(SIGNED_IN));
  }

  async function signOut() {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    setSession({ state: "out" });
    setExpired(false);
    go("/");
  }

  if (session.state === "checking") {
    return (
      <Frame>
        <p role="status">Checking whether the demo is running.</p>
      </Frame>
    );
  }
  if (session.state === "asleep") {
    return (
      <Frame>
        <div className="narrow">
          <h1>The demo is asleep</h1>
          <p>
            It is switched off when nobody is using it, or it may still be starting. This page
            checks again every 15 seconds.
          </p>
          <button type="button" onClick={check}>
            Check now
          </button>
        </div>
      </Frame>
    );
  }
  if (session.state === "out") {
    return (
      <Frame>
        <Account onSignedIn={signedIn} />
      </Frame>
    );
  }
  return (
    <Frame me={session.me} onSignOut={signOut}>
      {/* The key drops everything on screen when a different person signs in. */}
      <Pages key={session.me.username} me={session.me} onChanged={check} />
      {expired && <Expired me={session.me} onSignedIn={signedIn} />}
    </Frame>
  );
}

const loadReference = (signal: AbortSignal) => api<Reference>("/reference", { signal });

function Pages({ me, onChanged }: { me: Me; onChanged: () => Promise<void> }) {
  const path = usePath();
  const reference = useLoad(loadReference);

  if (me.role === "analyst") {
    const found = path.match(/^\/cases\/(\d+)$/);
    if (found) return <Case key={found[1]} id={Number(found[1])} />;
    if (path === "/") return <Queue />;
    return <Missing />;
  }
  if (!["/", "/transactions"].includes(path)) return <Missing />;
  if (!reference.data) {
    return reference.error ? (
      <Problem error={reference.error} retry={reference.reload} />
    ) : (
      <p role="status">Loading.</p>
    );
  }
  if (!me.home) return <HomePlace reference={reference.data} onSaved={onChanged} />;
  if (path === "/transactions") return <Transactions />;
  return <CheckCharge home={me.home} reference={reference.data} />;
}

function Missing() {
  return (
    <div className="narrow">
      <h1>Page not found</h1>
      <p>
        <Link href="/">Go to the start page</Link>
      </p>
    </div>
  );
}

function Frame(props: { me?: Me; onSignOut?: () => void; children: ReactNode }) {
  const path = usePath();
  const links: [string, string][] =
    props.me?.role === "analyst"
      ? [["/", "Review queue"]]
      : [
          ["/", "Check a charge"],
          ["/transactions", "My transactions"],
        ];
  return (
    <>
      <header>
        <Link href="/" className="brand">
          Card fraud and risk <span>demo</span>
        </Link>
        {props.me && (
          <>
            <nav aria-label="Main">
              {links.map(([href, name]) => (
                <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>
                  {name}
                </Link>
              ))}
            </nav>
            <div className="who">
              <span>{props.me.username}</span>
              <button type="button" className="quiet" onClick={props.onSignOut}>
                Sign out
              </button>
            </div>
          </>
        )}
      </header>
      <main>{props.children}</main>
      <Disclaimer />
    </>
  );
}

/** Opens over the page, so a half-filled form is still there afterwards. */
function Expired({ me, onSignedIn }: { me: Me; onSignedIn: (me: Me) => void }) {
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => box.current?.showModal?.(), []);
  return (
    <dialog ref={box} aria-labelledby="expired" onCancel={(event) => event.preventDefault()}>
      <h2 id="expired">Please sign in again</h2>
      <p>You were signed out after a while without activity. What you typed is still here.</p>
      <SignIn username={me.username} onSignedIn={onSignedIn} />
    </dialog>
  );
}
