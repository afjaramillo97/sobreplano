// "Guardado" (SPEC 17b): what the person chose to keep in the account, each with its day and its
// "Borrar". The simulation and the profile side by side, the advisor's answers below. Deleting here
// leaves what the browser has, and says so.
import { type ReactNode, useEffect, useRef, useState } from "react";

import AnswerMarkdown from "@/components/advisor/AnswerMarkdown";
import { TabFailed, TabHeading, TabLoading } from "@/components/follow/TabParts";
import { useLoaded } from "@/components/follow/useLoaded";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  type AccountClient,
  fetchCards,
  type Note,
  type Result,
  type SavedProfile,
  type SavedSimulation,
} from "@/lib/account/api";
import { followingFailure } from "@/lib/account/following";
import { MAX_NOTES } from "@/lib/account/keeping";
import { dayOf, profileFrom, profileRows, type Row, simulationFrom, simulationRows } from "@/lib/account/simulation";
import { linkPolicy, linksIn } from "@/lib/advisor/links";
import { formatDate } from "@/lib/format";
import type { ReferenceRate } from "@/lib/reference-rate";
import type { SearchItem } from "@/lib/search";
import { Rows } from "./Rows";

/** What the build knows and the answers and the simulation need. */
export type SavedContext = {
  reference: ReferenceRate;
  /** The developers' hosts, the project of each of their pages, and the hosts of the official texts. */
  developerHosts: string[];
  officialHosts: string[];
  pages: Record<string, string>;
};

type Data = {
  simulation: SavedSimulation | null;
  profile: SavedProfile | null;
  notes: Note[];
  cards: ReadonlyMap<string, SearchItem>;
};

const cardClass =
  "flex flex-col gap-4 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-6";
const linkClass = "font-bold text-action-soft-text underline underline-offset-4 hover:text-action";

export function SavedTab({ api, context }: { api: AccountClient; context: SavedContext }) {
  const [loaded, retry, set] = useLoaded<Data>(async () => {
    const [simulation, profile, notes, cards] = await Promise.all([
      api.simulation(),
      api.profile(),
      api.notes(),
      fetchCards(),
    ]);
    return simulation.ok && profile.ok && notes.ok && cards
      ? { simulation: simulation.data, profile: profile.data, notes: notes.data, cards }
      : null;
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const message = useRef<HTMLParagraphElement>(null);
  // "Borrar" goes away with what it deleted: the focus goes to what happened, which is then read.
  useEffect(() => {
    if (status) message.current?.focus();
  }, [status]);

  if (loaded.state === "loading") return <TabLoading label="Cargando lo que guardaste…" />;
  if (loaded.state === "failed") return <TabFailed onRetry={retry} />;
  const data = loaded.data;

  const remove = async (call: Promise<Result<undefined>>, done: string, left: Partial<Data>) => {
    setBusy(true);
    setError(null);
    setStatus("");
    const deleted = await call;
    setBusy(false);
    // A 404 is something another tab deleted: gone all the same.
    if (!deleted.ok && deleted.failure !== "no-account") return setError(followingFailure(deleted.failure));
    set({ ...data, ...left });
    setStatus(done);
  };
  const deleteButton = (name: string, onClick: () => void) => (
    <Button
      type="button"
      size="sm"
      variant="ghost"
      disabled={busy}
      aria-label={`Borrar ${name}`}
      onClick={onClick}
      className="text-destructive"
    >
      Borrar
    </Button>
  );
  const { simulation, profile, notes, cards } = data;

  return (
    <div className="flex flex-col gap-6">
      <TabHeading title="Guardado">
        Lo que elegiste guardar en tu cuenta. Lo ves en todos tus dispositivos cuando ingresas.
      </TabHeading>
      <p ref={message} tabIndex={-1} className="text-body-sm font-bold text-text-primary outline-hidden empty:hidden">
        {status}
      </p>
      {error && (
        <p role="alert" className="text-body-sm font-bold text-destructive">
          {error}
        </p>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card
          title="Tu simulación"
          day={simulation && `Guardada el ${dayOf(simulation.saved_at)}`}
          rows={simulation && simulationRows(simulationFrom(simulation).value, context.reference)}
          empty="Todavía no la guardas en tu cuenta. Haz tus cuentas en la calculadora y toca “Guardar en mi cuenta”."
        >
          <a href="/calculadora/" className={buttonVariants({ variant: "outline", size: "sm" })}>
            {simulation ? "Abrir en la calculadora" : "Ir a la calculadora"}
          </a>
          {simulation &&
            deleteButton("tu simulación", () =>
              void remove(
                api.deleteSimulation(),
                "Borramos tu simulación de tu cuenta. La de este navegador, si hay una, se queda.",
                { simulation: null },
              ),
            )}
        </Card>
        <Card
          title="Tu perfil de subsidio"
          day={profile && `Guardado el ${dayOf(profile.saved_at)}`}
          rows={profile && profileRows(profileFrom(profile).value)}
          empty="Está solo en el navegador donde lo llenaste. Puedes guardarlo desde “Mi perfil”, en el asesor."
        >
          <a href="/asesor/#mi-perfil" className={buttonVariants({ variant: "outline", size: "sm" })}>
            {profile ? "Cambiar mi perfil" : "Ir a Mi perfil"}
          </a>
          {profile &&
            deleteButton("tu perfil de subsidio", () =>
              void remove(
                api.deleteProfile(),
                "Borramos tu perfil de tu cuenta. El de este navegador, si hay uno, se queda.",
                { profile: null },
              ),
            )}
        </Card>
      </div>

      {notes.length === 0 ? (
        <Card
          title="Respuestas del asesor"
          empty="Toca “Guardar esta respuesta” debajo de cualquier respuesta para encontrarla aquí."
        >
          <a href="/asesor/" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Preguntarle al asesor
          </a>
        </Card>
      ) : (
        <section aria-labelledby="respuestas" className="mt-2 flex flex-col gap-4">
          <div className="flex items-baseline justify-between gap-4">
            <h2 id="respuestas" className="text-title font-bold text-text-primary">
              Respuestas del asesor
            </h2>
            <p className="text-body-sm text-text-secondary tabular-nums">
              {notes.length} de {MAX_NOTES}
            </p>
          </div>
          <ul className="flex flex-col gap-4">
            {notes.map((note) => (
              <li key={note.id} className={cardClass}>
                <Answer note={note} cards={cards} context={context}>
                  {deleteButton(`la respuesta del ${formatDate(note.answered_on)}`, () =>
                    void remove(api.deleteNote(note.id), "Borramos la respuesta.", {
                      notes: notes.filter(({ id }) => id !== note.id),
                    }),
                  )}
                </Answer>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

type CardProps = { title: string; day?: string | null; rows?: Row[] | null; empty: string; children: ReactNode };

/** The simulation or the profile with its day and its rows; without them, how to save it. */
function Card({ title, day, rows, empty, children }: CardProps) {
  return (
    <section className={cardClass}>
      <div className="flex flex-col gap-1">
        <h2 className="text-title font-bold text-text-primary">{title}</h2>
        <p className="text-body-sm text-text-secondary">{day ?? empty}</p>
      </div>
      {rows && (
        <div className="flex flex-col gap-2">
          <Rows rows={rows} />
        </div>
      )}
      <div className="mt-auto flex flex-wrap items-center gap-2">{children}</div>
    </section>
  );
}

type AnswerProps = {
  note: Note;
  cards: ReadonlyMap<string, SearchItem>;
  context: SavedContext;
  children: ReactNode;
};

/** The answer as it was given, with links to the projects it names or, without them, to its rule. */
function Answer({ note, cards, context, children }: AnswerProps) {
  const { developerHosts, officialHosts, pages } = context;
  const [policy] = useState(() => linkPolicy([...developerHosts, ...officialHosts], pages));
  const projects = note.projects.flatMap((slug) => cards.get(slug) ?? []);
  const rule = projects.length === 0 ? linksIn(note.text, linkPolicy(officialHosts))[0] : undefined;
  return (
    <>
      <p className="text-body-sm text-text-secondary">
        <span className="font-bold text-text-primary">Respuesta del {formatDate(note.answered_on)}.</span> Los precios
        pueden haber cambiado.
      </p>
      <div className="text-body text-text-primary">
        <AnswerMarkdown text={note.text} policy={policy} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap gap-x-4 gap-y-2 text-body-sm">
          {projects.map(({ slug, name }) => (
            <a key={slug} href={`/proyectos/${slug}/`} className={linkClass}>
              {name}
            </a>
          ))}
          {rule && (
            <a href={rule.href} target="_blank" rel="noopener noreferrer" className={linkClass}>
              Ver la norma<span className="sr-only"> (se abre en otra pestaña)</span>
            </a>
          )}
        </div>
        <div className="ml-auto">{children}</div>
      </div>
    </>
  );
}

export default SavedTab;
