import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useGet, useSave } from "../api/client";
import type { MailStatus, Plugin, PluginProbe } from "../api/types";
import { Check, ConfirmDialog, Dialog, DialogActions, Field, Form, Notice, PageHeader, Problem, Tag } from "../components/ui";

/** The services Kinbudget can use, such as the mailbox reader: list, test, add and remove them. */
export function Plugins() {
  const { t } = useTranslation();
  const list = useGet<Plugin[]>("/plugins");
  const mail = useGet<MailStatus>("/mail").data;
  const [editing, setEditing] = useState<Plugin | "new" | null>(null);
  const [removing, setRemoving] = useState<Plugin | null>(null);
  const items = list.data ?? [];
  return (
    <div className="space-y-5">
      <PageHeader title={t("nav.plugins")} />
      <p className="max-w-2xl text-soft">{t("plugins.intro")}</p>
      {mail && !mail.enabled && <Notice tone="warn">{t("plugins.mailOff")}</Notice>}
      <Problem error={list.error} />
      <ul className="space-y-3">
        {items.map((plugin) => (
          <PluginCard key={plugin.id ?? "builtin"} plugin={plugin} onEdit={() => setEditing(plugin)} onRemove={() => setRemoving(plugin)} />
        ))}
      </ul>
      <button className="btn btn-main" onClick={() => setEditing("new")}>
        {t("plugins.add")}
      </button>
      {editing && <PluginForm key={editing === "new" ? "new" : editing.id} plugin={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {removing && <ConfirmRemove plugin={removing} onClose={() => setRemoving(null)} />}
    </div>
  );
}

const KIND_LABELS = { mail: "plugins.kindMail", subscriptions: "plugins.kindSubscriptions", other: "plugins.kindOther" } as const;
const KIND_HINTS = { mail: "plugins.kindMailHint", subscriptions: "plugins.kindSubscriptionsHint", other: "plugins.kindOtherHint" } as const;
const ADAPTER_LABELS = { wallos: "plugins.adapterWallos", json: "plugins.adapterJson" } as const;
const USE_LABELS = { mail: "plugins.use", subscriptions: "plugins.useSubscriptions" } as const;

function statusOf(plugin: Plugin): { tone: "info" | "warn"; text: string } {
  if (plugin.builtin && !plugin.address) return { tone: "warn", text: "plugins.notSetUp" };
  if (!plugin.enabled) return { tone: "warn", text: "plugins.off" };
  return plugin.in_use ? { tone: "info", text: "plugins.inUse" } : { tone: "warn", text: "plugins.notInUse" };
}

function PluginCard(props: { plugin: Plugin; onEdit: () => void; onRemove: () => void }) {
  const { t } = useTranslation();
  const { plugin } = props;
  const testPath = plugin.builtin ? "/plugins/builtin/test" : `/plugins/${plugin.id}/test`;
  const test = useSave(() => api<PluginProbe>(testPath, "POST"));
  const change = useSave((body: Record<string, unknown>) => api(`/plugins/${plugin.id}`, "PATCH", body));
  const status = statusOf(plugin);
  const canTest = !plugin.builtin || plugin.address !== null;
  return (
    <li className="space-y-3 rounded-xl border border-line bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-1">{plugin.name}</h2>
        <Tag tone={status.tone}>{t(status.text)}</Tag>
        <Tag tone="info">{t(KIND_LABELS[plugin.kind])}</Tag>
        {plugin.adapter && <Tag tone="info">{t(ADAPTER_LABELS[plugin.adapter])}</Tag>}
        {plugin.builtin && <Tag tone="info">{t("plugins.builtin")}</Tag>}
        {plugin.has_key && <Tag tone="info">{t("plugins.hasKey")}</Tag>}
      </div>
      {plugin.description && <p className="text-soft">{plugin.description}</p>}
      {plugin.address && (
        <p className="text-sm">
          <span className="text-soft">{t("plugins.address")}: </span>
          <code className="break-all">{plugin.address}</code>
        </p>
      )}
      {test.data && <ProbeResult probe={test.data} />}
      <Problem error={test.error ?? change.error} />
      <div className="flex flex-wrap gap-2">
        {canTest && (
          <button className="btn" disabled={test.isPending} onClick={() => test.mutate(undefined)}>
            {t(test.isPending ? "plugins.testing" : "plugins.test")}
          </button>
        )}
        {!plugin.builtin && plugin.kind !== "other" && plugin.enabled && !plugin.in_use && (
          <button className="btn btn-main" disabled={change.isPending} onClick={() => change.mutate({ in_use: true })}>
            {t(USE_LABELS[plugin.kind])}
          </button>
        )}
        {!plugin.builtin && plugin.in_use && (
          <button className="btn" disabled={change.isPending} onClick={() => change.mutate({ in_use: false })}>
            {t("plugins.stopUsing")}
          </button>
        )}
        {!plugin.builtin && (
          <>
            <button className="btn" onClick={props.onEdit}>
              {t("plugins.edit")}
            </button>
            <button className="btn" onClick={props.onRemove}>
              {t("plugins.remove")}
            </button>
          </>
        )}
      </div>
    </li>
  );
}

function ProbeResult({ probe }: { probe: PluginProbe }) {
  const { t } = useTranslation();
  if (!probe.reachable || probe.error) return <Notice tone="bad">{probe.error}</Notice>;
  return (
    <Notice tone={probe.ready ? "info" : "warn"}>
      <p className="font-medium">{probe.ready ? t("plugins.connected") : t("plugins.notReady")}</p>
      {probe.found !== null ? (
        <p>{t("plugins.found", { count: probe.found })}</p>
      ) : probe.http_status !== null ? (
        <p>{t("plugins.answered", { status: probe.http_status })}</p>
      ) : (
        <p>{probe.job_types.length ? t("plugins.offers", { jobs: probe.job_types.join(", ") }) : t("plugins.offersNone")}</p>
      )}
    </Notice>
  );
}

interface Draft {
  kind: Plugin["kind"];
  adapter: "wallos" | "json";
  connection: "cluster" | "address";
  scheme: "http" | "https";
  host: string;
  name: string;
  description: string;
  namespace: string;
  service: string;
  port: string;
  api_key: string;
  remove_key: boolean;
  enabled: boolean;
}

const DNS = "[a-z0-9]([\\-a-z0-9]{0,61}[a-z0-9])?";

function PluginForm({ plugin, onClose }: { plugin: Plugin | null; onClose: () => void }) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState<Draft>({
    kind: plugin?.kind ?? "mail",
    adapter: plugin?.adapter ?? "wallos",
    connection: plugin?.connection ?? "cluster",
    scheme: plugin?.scheme ?? "http",
    host: plugin?.host ?? "",
    name: plugin?.name ?? "",
    description: plugin?.description ?? "",
    namespace: plugin?.namespace ?? "",
    service: plugin?.service ?? "",
    port: String(plugin?.port ?? 3000),
    api_key: "",
    remove_key: false,
    enabled: plugin?.enabled ?? true,
  });
  const set = (change: Partial<Draft>) => setDraft((was) => ({ ...was, ...change }));
  const inCluster = draft.connection === "cluster";
  const subscriptions = draft.kind === "subscriptions";
  // Mail and subscriptions plugins can use a key; other services are only checked.
  const keyed = draft.kind !== "other";
  const fields = {
    ...(subscriptions ? { adapter: draft.adapter } : {}),
    name: draft.name.trim(),
    description: draft.description.trim(),
    connection: draft.connection,
    port: Number(draft.port),
    ...(inCluster
      ? { namespace: draft.namespace.trim(), service: draft.service.trim() }
      : { scheme: draft.scheme, host: draft.host.trim() }),
  };
  const key = keyed ? draft.api_key.trim() : "";
  const typed = draft.host.trim();
  const host = typed.includes(":") ? `[${typed}]` : typed;
  const address = inCluster
    ? `http://${draft.service.trim() || "…"}.${draft.namespace.trim() || "…"}.svc.cluster.local:${fields.port || "…"}`
    : `${draft.scheme}://${host || "…"}:${fields.port || "…"}`;

  const save = useSave(
    () =>
      plugin
        ? api(`/plugins/${plugin.id}`, "PATCH", {
            ...fields,
            enabled: draft.enabled,
            // Left out, the saved key stays. An empty one removes it.
            ...(key ? { api_key: key } : draft.remove_key ? { api_key: "" } : {}),
          })
        : api("/plugins", "POST", { ...fields, kind: draft.kind, ...(key ? { api_key: key } : {}) }),
    onClose,
  );
  const test = useSave(() =>
    api<PluginProbe>(`/plugins/test${plugin?.has_key && !draft.remove_key ? `?key_from=${plugin.id}` : ""}`, "POST", {
      ...fields,
      kind: draft.kind,
      ...(key ? { api_key: key } : {}),
    }),
  );

  return (
    <Dialog title={t(plugin ? "plugins.edit" : "plugins.add")} onClose={onClose}>
      <Form className="space-y-4" onSubmit={() => save.mutate(undefined)}>
        <Field label={t("plugins.name")}>
          <input className="field" required maxLength={60} value={draft.name} onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label={t("plugins.description")}>
          <input className="field" maxLength={200} value={draft.description} onChange={(e) => set({ description: e.target.value })} />
        </Field>
        <Field label={t("plugins.kind")} hint={t(KIND_HINTS[draft.kind])}>
          <select
            className="field"
            value={draft.kind}
            disabled={plugin !== null}
            onChange={(e) => set({ kind: e.target.value as Draft["kind"] })}
          >
            <option value="mail">{t("plugins.kindMail")}</option>
            <option value="subscriptions">{t("plugins.kindSubscriptions")}</option>
            <option value="other">{t("plugins.kindOther")}</option>
          </select>
        </Field>
        {subscriptions && (
          <Field label={t("plugins.adapter")} hint={t(draft.adapter === "wallos" ? "plugins.adapterWallosHint" : "plugins.adapterJsonHint")}>
            <select className="field" value={draft.adapter} onChange={(e) => set({ adapter: e.target.value as Draft["adapter"] })}>
              <option value="wallos">{t("plugins.adapterWallos")}</option>
              <option value="json">{t("plugins.adapterJson")}</option>
            </select>
          </Field>
        )}
        <Field label={t("plugins.connection")} hint={t(inCluster ? "plugins.inClusterHint" : "plugins.atAddressHint")}>
          <select className="field" value={draft.connection} onChange={(e) => set({ connection: e.target.value as Draft["connection"] })}>
            <option value="cluster">{t("plugins.inCluster")}</option>
            <option value="address">{t("plugins.atAddress")}</option>
          </select>
        </Field>
        {inCluster ? (
          <>
            <Field label={t("plugins.namespace")} hint={t("plugins.namespaceHint")}>
              <input
                className="field"
                required
                pattern={DNS}
                autoCapitalize="none"
                spellCheck={false}
                value={draft.namespace}
                onChange={(e) => set({ namespace: e.target.value })}
              />
            </Field>
            <Field label={t("plugins.service")} hint={t("plugins.serviceHint")}>
              <input
                className="field"
                required
                pattern={DNS}
                autoCapitalize="none"
                spellCheck={false}
                value={draft.service}
                onChange={(e) => set({ service: e.target.value })}
              />
            </Field>
          </>
        ) : (
          <>
            <Field label={t("plugins.scheme")}>
              <select className="field" value={draft.scheme} onChange={(e) => set({ scheme: e.target.value as Draft["scheme"] })}>
                <option value="http">http</option>
                <option value="https">https</option>
              </select>
            </Field>
            <Field label={t("plugins.host")} hint={t("plugins.hostHint")}>
              <input
                className="field"
                required
                maxLength={253}
                autoCapitalize="none"
                spellCheck={false}
                value={draft.host}
                onChange={(e) => set({ host: e.target.value })}
              />
            </Field>
          </>
        )}
        <Field label={t("plugins.port")}>
          <input className="field num" type="number" required min={1} max={65535} value={draft.port} onChange={(e) => set({ port: e.target.value })} />
        </Field>
        {keyed && (
        <Field label={t(subscriptions && draft.adapter === "wallos" ? "plugins.apiKeyWallos" : "plugins.apiKey")} hint={plugin?.has_key && !draft.remove_key ? t("plugins.apiKeySaved") : t("plugins.apiKeyHint")}>
          <input
            className="field"
            type="password"
            autoComplete="off"
            maxLength={200}
            value={draft.api_key}
            onChange={(e) => set({ api_key: e.target.value })}
          />
        </Field>
        )}
        {keyed && plugin?.has_key && <Check label={t("plugins.removeKey")} checked={draft.remove_key} onChange={(on) => set({ remove_key: on })} />}
        {plugin && <Check label={t("plugins.switchedOn")} checked={draft.enabled} onChange={(on) => set({ enabled: on })} />}
        <p className="text-sm">
          <span className="text-soft">{t("plugins.address")}: </span>
          <code className="break-all">{address}</code>
        </p>
        {test.data && <ProbeResult probe={test.data} />}
        <Problem error={save.error ?? test.error} />
        <DialogActions onCancel={onClose}>
          <button type="button" className="btn" disabled={test.isPending} onClick={() => test.mutate(undefined)}>
            {t(test.isPending ? "plugins.testing" : "plugins.test")}
          </button>
          <button className="btn btn-main" disabled={save.isPending}>
            {t("common.save")}
          </button>
        </DialogActions>
      </Form>
    </Dialog>
  );
}

function ConfirmRemove({ plugin, onClose }: { plugin: Plugin; onClose: () => void }) {
  const { t } = useTranslation();
  const remove = useSave(() => api(`/plugins/${plugin.id}`, "DELETE"), onClose);
  return (
    <ConfirmDialog
      title={t("plugins.remove")}
      action={t("plugins.remove")}
      pending={remove.isPending}
      error={remove.error}
      onConfirm={() => remove.mutate(undefined)}
      onClose={onClose}
    >
      <p>{t("plugins.confirmRemove", { name: plugin.name })}</p>
    </ConfirmDialog>
  );
}
