import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { conditions, label, useInventory } from "../assets/api";
import type { Asset, AssetListItem, Page } from "../assets/api";
import { Pager } from "../spreadsheets/Pager";
import { useDownload, useTask } from "../spreadsheets/api";
import { itemLabel, params, useDebounced, usePeopleQuery } from "./api";
import type {
  Allocation,
  AllocationAction,
  AllocationSelection,
  Outcome,
  Person,
} from "./api";
import { AssetSelector } from "./AssetSelector";
import { Selector } from "./Selector";

type Selection = AllocationSelection & { name: string };
const actionTitles = {
  assign: "Assign asset",
  return: "Return asset",
  transfer: "Transfer asset",
};
const reports = {
  current: "Current assets",
  history: "Allocation history",
  returned: "Returned assets",
  department: "Current assets by department",
  expected: "Expected returns",
  overdue: "Overdue returns",
};

export function AllocationPanel({
  asset,
  person,
}: {
  asset?: Asset;
  person?: Person;
}) {
  const [history, setHistory] = useState(false);
  const [action, setAction] = useState<AllocationAction | null>(null);
  const [bulk, setBulk] = useState(false);
  const [boundAllocation, setBoundAllocation] = useState<
    Allocation | undefined
  >(undefined);
  const [notice, setNotice] = useState("");
  const scope = params({
    asset_id: asset?.id ?? null,
    person_id: person?.id ?? null,
  });
  const current = usePeopleQuery<Page<Allocation>>(
    `/allocations?${scope}&limit=1`,
    !!asset,
  );
  const assignment = current.data?.items[0];
  const personActive =
    person && person.status === "active" && !person.archived_at;
  const assetAssignable =
    !!asset &&
    current.isSuccess &&
    !asset.archived_at &&
    (asset.status === "available" || asset.status === "in_use") &&
    !["damaged", "non_functional"].includes(asset.condition) &&
    !assignment;
  function begin(
    operation: AllocationAction,
    multiple = false,
    row?: Allocation,
  ) {
    setNotice("");
    setBulk(multiple);
    setBoundAllocation(row);
    setAction(operation);
  }
  return (
    <section className="detail-section">
      <h2>{asset ? "Allocation" : "Current assets"}</h2>
      {asset && current.isPending && (
        <p role="status">Checking current holder…</p>
      )}
      {asset && current.isError && (
        <p role="alert">
          {current.error.message}{" "}
          <button onClick={() => void current.refetch()}>Retry holder</button>
        </p>
      )}
      {asset &&
        current.isSuccess &&
        (assignment ? (
          <dl className="detail-grid">
            <div>
              <dt>Current holder</dt>
              <dd>
                <Link to={`/people/${assignment.person_id}`}>
                  {assignment.person_name}
                </Link>
              </dd>
            </div>
            <div>
              <dt>Assigned</dt>
              <dd>
                {assignment.assigned_at ??
                  (assignment.assigned_at_precision === "unknown"
                    ? `Date unknown${assignment.observed_at ? ` (observed ${assignment.observed_at})` : ""}`
                    : "—")}
              </dd>
            </div>
            <div>
              <dt>Expected return</dt>
              <dd>{assignment.expected_return_at ?? "—"}</dd>
            </div>
          </dl>
        ) : (
          <p>
            {asset.status === "in_use"
              ? "No named holder (marked In use — shared or unassigned)."
              : "No current holder."}
          </p>
        ))}
      {asset && current.isSuccess && !assignment && !assetAssignable && (
        <p>
          {asset.archived_at
            ? "Restore this asset before assigning it."
            : ["damaged", "non_functional"].includes(asset.condition)
              ? `Cannot assign while condition is ${label(asset.condition)}.`
              : `Cannot assign while status is ${label(asset.status)}.`}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {!action && (
        <div className="form-actions">
          {(assetAssignable || personActive) && (
            <button onClick={() => begin("assign")}>Assign asset</button>
          )}
          {assignment && (
            <button className="secondary" onClick={() => begin("return")}>
              Return asset
            </button>
          )}
          {assignment && (
            <button className="secondary" onClick={() => begin("transfer")}>
              Transfer asset
            </button>
          )}
          {personActive && (
            <button className="secondary" onClick={() => begin("assign", true)}>
              Bulk assign
            </button>
          )}
          {person && (
            <button className="secondary" onClick={() => begin("return", true)}>
              Bulk return
            </button>
          )}
          <button className="secondary" onClick={() => setHistory(!history)}>
            {history ? "Hide allocation history" : "Show allocation history"}
          </button>
          {person && (
            <Link to={`/people/reports?person_id=${person.id}`}>
              Handover and return reports
            </Link>
          )}
        </div>
      )}
      {action && (
        <MovementForm
          key={`${action}-${bulk}-${boundAllocation?.id ?? "none"}`}
          action={action}
          bulk={bulk}
          asset={asset}
          person={person}
          current={boundAllocation ?? assignment}
          boundAllocation={boundAllocation}
          close={() => {
            setBoundAllocation(undefined);
            setAction(null);
          }}
          done={(message) => {
            setNotice(message);
            if (!bulk) {
              setBoundAllocation(undefined);
              setAction(null);
            }
          }}
        />
      )}
      {person && (
        <AllocationList
          key="current"
          scope={scope}
          title="Current assets table"
          personActions
          onTransfer={(entry) => begin("transfer", false, entry)}
          onReturn={(entry) => begin("return", false, entry)}
        />
      )}
      {history && (
        <AllocationList
          key="history"
          scope={`${scope}&view=history`}
          title="Allocation history table"
        />
      )}
    </section>
  );
}

function localDate() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 10);
}

function MovementForm({
  action: initialAction,
  bulk,
  asset,
  person,
  current: startingAllocation,
  boundAllocation,
  close,
  done,
}: {
  action: AllocationAction;
  bulk: boolean;
  asset?: Asset;
  person?: Person;
  current?: Allocation;
  boundAllocation?: Allocation;
  close: () => void;
  done: (message: string) => void;
}) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const [action, setAction] = useState<AllocationAction>(initialAction);
  const [selectedHolder, setSelectedHolder] = useState<{
    id: string;
    version: number;
    person_id: string;
    person_name: string;
    assigned_at: string | null;
  } | null>(null);
  const transferringAway = !!boundAllocation && action === "transfer";
  const [recipient, setRecipient] = useState({
    id: person && !transferringAway ? person.id : "",
    name: person && !transferringAway ? person.full_name : "",
  });
  const [chosen, setChosen] = useState<Selection[]>([]);
  const [chosenAsset, setChosenAsset] = useState<AssetListItem | null>(null);
  const [returnSearch, setReturnSearch] = useState("");
  const [returnValue, setReturnValue] = useState("");
  const returnQuery = useDebounced(returnSearch);
  const returns = usePeopleQuery<Page<Allocation>>(
    `/allocations?${params({ person_id: person?.id ?? null, limit: 25, q: returnQuery })}`,
    !!person && bulk && action === "return",
  );
  const [mode, setMode] = useState("strict");
  const [skip, setSkip] = useState<string[]>([]);
  const [pending, setPending] = useState<{
    id: string;
    body: object;
    rows: Outcome[];
  } | null>(null);
  const [result, setResult] = useState<Outcome[] | null>(null);
  const [confirmAttempt, setConfirmAttempt] = useState<object | null>(null);
  const [current] = useState(startingAllocation);
  const [fixed] = useState<Selection | null>(() =>
    asset
      ? {
          asset_id: asset.id,
          version: current?.asset_version ?? asset.version,
          allocation_version: current?.version,
          name: itemLabel(asset),
        }
      : boundAllocation
        ? {
            asset_id: boundAllocation.asset_id,
            version: boundAllocation.asset_version,
            allocation_version: boundAllocation.version,
            name: `${boundAllocation.asset_code} ${boundAllocation.asset_name}`,
          }
        : null,
  );
  const activeHolder = current ?? selectedHolder;
  const selections = fixed ? [fixed] : chosen;
  const needsRecipient = action !== "return" && (!person || transferringAway);

  async function refresh() {
    await Promise.all(
      ["assets", "people", "allocations", "activity", "licenses"].map((key) =>
        queries.invalidateQueries({ queryKey: ["inventory", key] }),
      ),
    );
  }

  return (
    <div className="detail-section">
      <h3>
        {bulk
          ? action === "assign"
            ? "Bulk assignment"
            : "Bulk return"
          : actionTitles[action]}
      </h3>
      {fixed && (
        <p>
          {fixed.name}
          {current ? ` · Holder ${current.person_name}` : ""}
          {asset
            ? ` · Condition ${label(asset.condition)}`
            : boundAllocation?.asset_condition
              ? ` · Condition ${label(boundAllocation.asset_condition)}`
              : ""}
        </p>
      )}
      {person && (
        <p>
          {transferringAway
            ? `Current holder: ${person.full_name}`
            : `Recipient: ${person.full_name}`}
        </p>
      )}
      {selectedHolder && person && (
        <p role="status">
          Explicit transfer: currently held by{" "}
          <strong>{selectedHolder.person_name}</strong>{" "}
          {selectedHolder.assigned_at
            ? `since ${selectedHolder.assigned_at}`
            : "(assignment date unknown)"}
          . Submitting transfers custody to {person.full_name}.
        </p>
      )}
      {!pending && (
        <form
          className="inventory-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (!selections.length) return;
            const data = new FormData(event.currentTarget);
            const body = {
              action,
              person_id: needsRecipient
                ? recipient.id || null
                : (person?.id ?? activeHolder?.person_id ?? null),
              date: data.get("date"),
              expected_return_at: data.get("expected_return_at") || null,
              condition: data.get("condition") || null,
              resulting_status: data.get("resulting_status") || null,
              notes: data.get("notes") || null,
            };
            const assets = selections.map(
              ({ asset_id, version, allocation_version }) => ({
                asset_id,
                version,
                allocation_version,
              }),
            );
            if (bulk) {
              const requestBody = { ...body, assets };
              void task.run("Checking selected assets…", async () => {
                const rows = await request<Outcome[]>("/allocations/preview", {
                  method: "POST",
                  body: requestBody,
                });
                setPending({
                  id: crypto.randomUUID(),
                  body: requestBody,
                  rows,
                });
              });
            } else {
              void task.run("Saving allocation…", async () => {
                await request("/allocations", {
                  method: "POST",
                  body: { ...body, ...assets[0] },
                });
                await refresh();
                done(
                  action === "assign"
                    ? "Asset assigned."
                    : action === "return"
                      ? "Asset returned."
                      : "Asset transferred.",
                );
              });
            }
          }}
        >
          <fieldset disabled={!!task.pending}>
            <legend>Allocation details</legend>
            <div className="field-grid">
              {needsRecipient && (
                <Selector
                  label="Recipient"
                  path="/people?status=active"
                  value={recipient.id}
                  selected={recipient.name}
                  required
                  exclude={activeHolder ? [activeHolder.person_id] : []}
                  choose={(id, item) =>
                    setRecipient({ id, name: item ? itemLabel(item) : "" })
                  }
                />
              )}
              {!fixed && (action === "assign" || selectedHolder) && (
                <div className="wide-field">
                  <AssetSelector
                    label="Asset"
                    selected={chosenAsset}
                    targetPersonId={person?.id}
                    allowTransfer={!bulk}
                    exclude={bulk ? chosen.map((item) => item.asset_id) : []}
                    onSelect={(match, selectedMode) => {
                      setChosenAsset(match);
                      if (bulk) return;
                      if (
                        selectedMode === "transfer" &&
                        match.allocation_id &&
                        match.allocation_version &&
                        match.holder_id &&
                        match.holder_name
                      ) {
                        setAction("transfer");
                        setSelectedHolder({
                          id: match.allocation_id,
                          version: match.allocation_version,
                          person_id: match.holder_id,
                          person_name: match.holder_name,
                          assigned_at: match.holder_assigned_at,
                        });
                        setChosen([
                          {
                            asset_id: match.id,
                            version: match.version,
                            allocation_version: match.allocation_version,
                            name: itemLabel(match),
                          },
                        ]);
                      } else {
                        setAction("assign");
                        setSelectedHolder(null);
                        setChosen([
                          {
                            asset_id: match.id,
                            version: match.version,
                            name: itemLabel(match),
                          },
                        ]);
                      }
                    }}
                    onClear={() => {
                      setChosenAsset(null);
                      if (!bulk) {
                        setAction("assign");
                        setSelectedHolder(null);
                        setChosen([]);
                      }
                    }}
                  />
                </div>
              )}
              {person && bulk && action === "return" && (
                <div className="selector wide-field">
                  <label>
                    Search allocated assets
                    <input
                      type="search"
                      maxLength={128}
                      value={returnSearch}
                      onChange={(event) => setReturnSearch(event.target.value)}
                    />
                  </label>
                  <label>
                    Allocated asset
                    <select
                      value={returnValue}
                      onChange={(event) => setReturnValue(event.target.value)}
                    >
                      <option value="">Select an asset</option>
                      {returns.data?.items
                        .filter(
                          (entry) =>
                            !chosen.some(
                              (item) => item.asset_id === entry.asset_id,
                            ),
                        )
                        .map((entry) => (
                          <option key={entry.id} value={entry.id}>
                            {entry.asset_code} {entry.asset_name}
                          </option>
                        ))}
                    </select>
                  </label>
                  {returns.isError && (
                    <p role="alert">{returns.error.message}</p>
                  )}
                  {returns.data && returns.data.total > 25 && (
                    <small>Search to narrow these results.</small>
                  )}
                </div>
              )}
              <label>
                {action === "return"
                  ? "Return date"
                  : action === "transfer"
                    ? "Transfer date"
                    : "Assignment date"}
                <input
                  name="date"
                  type="date"
                  required
                  defaultValue={localDate()}
                  min={activeHolder?.assigned_at ?? undefined}
                />
              </label>
              {action !== "return" && (
                <label>
                  Expected return date
                  <input name="expected_return_at" type="date" />
                </label>
              )}
              {action !== "assign" && (
                <label>
                  {action === "return"
                    ? "Return condition"
                    : "Transfer condition"}
                  <select
                    name="condition"
                    required={action === "return"}
                    defaultValue=""
                  >
                    <option value="">
                      {action === "return"
                        ? "Select a condition"
                        : "Keep current condition"}
                    </option>
                    {conditions.map((condition) => (
                      <option value={condition} key={condition}>
                        {label(condition)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {action === "return" && (
                <label>
                  Resulting status
                  <select name="resulting_status" required defaultValue="">
                    <option value="">Select a status</option>
                    <option value="available">Available</option>
                    <option value="maintenance">Maintenance</option>
                  </select>
                </label>
              )}
            </div>
            {bulk && (
              <button
                className="secondary"
                type="button"
                disabled={
                  chosen.length >= 50 ||
                  !(action === "assign" ? chosenAsset : returnValue)
                }
                onClick={() => {
                  if (chosenAsset && action === "assign") {
                    setChosen([
                      ...chosen,
                      {
                        asset_id: chosenAsset.id,
                        version: chosenAsset.version,
                        name: itemLabel(chosenAsset),
                      },
                    ]);
                    setChosenAsset(null);
                  }
                  if (action === "return") {
                    const entry = returns.data?.items.find(
                      (item) => item.id === returnValue,
                    );
                    if (entry)
                      setChosen([
                        ...chosen,
                        {
                          asset_id: entry.asset_id,
                          version: entry.asset_version,
                          allocation_version: entry.version,
                          name: `${entry.asset_code} ${entry.asset_name}`,
                        },
                      ]);
                    setReturnValue("");
                  }
                }}
              >
                Add to selection
              </button>
            )}
            {bulk && !!chosen.length && (
              <ul className="activity-list">
                {chosen.map((item) => (
                  <li key={item.asset_id}>
                    {item.name}{" "}
                    <button
                      type="button"
                      className="secondary"
                      aria-label={`Remove ${item.name}`}
                      onClick={() =>
                        setChosen(chosen.filter((entry) => entry !== item))
                      }
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <label>
              Notes
              <textarea name="notes" maxLength={1000} />
            </label>
          </fieldset>
          <div className="form-actions">
            <button disabled={!!task.pending || !selections.length}>
              {bulk ? "Preview allocation" : actionTitles[action]}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={!!task.pending}
              onClick={close}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
      {pending && (
        <>
          <table>
            <thead>
              <tr>
                <th scope="col">Asset</th>
                <th scope="col">Result</th>
                {!result && <th scope="col">Skip</th>}
              </tr>
            </thead>
            <tbody>
              {(result ?? pending.rows).map((row) => {
                const name = selections.find(
                  (item) => item.asset_id === row.asset_id,
                )?.name;
                return (
                  <tr key={row.asset_id}>
                    <td>{name}</td>
                    <td>
                      {label(row.status)}
                      {row.message && ` · ${row.message}`}
                    </td>
                    {!result && (
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`Skip ${name}`}
                          checked={skip.includes(row.asset_id)}
                          disabled={!!confirmAttempt}
                          onChange={(event) =>
                            setSkip(
                              event.target.checked
                                ? [...skip, row.asset_id]
                                : skip.filter((id) => id !== row.asset_id),
                            )
                          }
                        />
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!result && (
            <div className="form-actions">
              <label>
                Execution mode
                <select
                  value={mode}
                  disabled={!!confirmAttempt}
                  onChange={(event) => setMode(event.target.value)}
                >
                  <option value="strict">Strict batch</option>
                  <option value="valid">Apply valid selections</option>
                </select>
              </label>
              <button
                disabled={
                  !!task.pending ||
                  (!confirmAttempt &&
                    mode === "strict" &&
                    pending.rows.some(
                      (row) =>
                        row.status === "failed" && !skip.includes(row.asset_id),
                    ))
                }
                onClick={() => {
                  const body = confirmAttempt ?? {
                    ...pending.body,
                    request_id: pending.id,
                    mode,
                    skip_assets: skip,
                  };
                  setConfirmAttempt(body);
                  void task.run("Applying allocation…", async () => {
                    const applied = await request<Outcome[]>(
                      "/allocations/execute",
                      { method: "POST", body },
                    );
                    setResult(applied);
                    await refresh();
                    const count = (status: Outcome["status"]) =>
                      applied.filter((row) => row.status === status).length;
                    done(
                      `${count("applied")} applied, ${count("failed")} failed, ${count("skipped")} skipped.`,
                    );
                  });
                }}
              >
                {confirmAttempt ? "Retry confirmation" : "Confirm allocation"}
              </button>
            </div>
          )}
          <button
            type="button"
            className="secondary"
            disabled={!!task.pending}
            onClick={close}
          >
            {result ? "Done" : "Close preview"}
          </button>
        </>
      )}
      {task.pending && <p role="status">{task.pending}</p>}
      {task.error && <p role="alert">{task.error}</p>}
    </div>
  );
}

function AllocationList({
  scope,
  title,
  personActions = false,
  onTransfer,
  onReturn,
}: {
  scope: string;
  title: string;
  personActions?: boolean;
  onTransfer?: (entry: Allocation) => void;
  onReturn?: (entry: Allocation) => void;
}) {
  const [offset, setOffset] = useState(0);
  const limit = 20;
  const page = usePeopleQuery<Page<Allocation>>(
    `/allocations?${scope}&limit=${limit}&offset=${offset}`,
  );
  return (
    <>
      {page.isPending && <p role="status">Loading allocations…</p>}
      {page.isError && (
        <p role="alert">
          {page.error.message}{" "}
          <button onClick={() => void page.refetch()}>Retry allocations</button>
        </p>
      )}
      {page.data?.items.length === 0 && <p>No allocations to show.</p>}
      {!!page.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label={title}
          tabIndex={0}
        >
          <table className="allocation-table">
            <thead>
              <tr>
                {[
                  "Asset",
                  ...(!personActions ? ["Holder"] : []),
                  "Assigned",
                  "Expected",
                  ...(!personActions ? ["Closed"] : []),
                  "Condition at handover",
                  ...(!personActions ? ["Condition at close", "Outcome"] : []),
                  "Notes",
                  ...(personActions ? ["Actions"] : []),
                ].map((heading) => (
                  <th scope="col" key={heading}>
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {page.data.items.map((entry) => (
                <tr key={entry.id}>
                  <td>
                    <Link to={`/assets/${entry.asset_id}`}>
                      {entry.asset_code} {entry.asset_name}
                    </Link>
                  </td>
                  {!personActions && (
                    <td>
                      <Link to={`/people/${entry.person_id}`}>
                        {entry.person_name}
                      </Link>
                    </td>
                  )}
                  <td>
                    {entry.assigned_at ? (
                      <time dateTime={entry.assigned_at}>
                        {entry.assigned_at}
                      </time>
                    ) : (
                      <span>
                        Date unknown
                        {entry.observed_at
                          ? ` (obs. ${entry.observed_at})`
                          : ""}
                      </span>
                    )}
                  </td>
                  <td>
                    {entry.expected_return_at ? (
                      <time dateTime={entry.expected_return_at}>
                        {entry.expected_return_at}
                      </time>
                    ) : (
                      "—"
                    )}
                  </td>
                  {!personActions && (
                    <td>
                      {entry.returned_at ? (
                        <time dateTime={entry.returned_at}>
                          {entry.returned_at}
                        </time>
                      ) : (
                        "—"
                      )}
                    </td>
                  )}
                  <td>{label(entry.assignment_condition)}</td>
                  {!personActions && (
                    <>
                      <td>
                        {entry.return_condition
                          ? label(entry.return_condition)
                          : "—"}
                      </td>
                      <td>
                        {entry.disposition
                          ? label(entry.disposition)
                          : "Active"}
                      </td>
                    </>
                  )}
                  <td>
                    {[entry.assignment_notes, entry.return_notes]
                      .filter(Boolean)
                      .join(" / ") || "—"}
                  </td>
                  {personActions && (
                    <td>
                      <div className="form-actions">
                        {onTransfer && (
                          <button
                            type="button"
                            className="secondary"
                            onClick={() => onTransfer(entry)}
                          >
                            Transfer
                          </button>
                        )}
                        {onReturn && (
                          <button
                            type="button"
                            className="secondary"
                            onClick={() => onReturn(entry)}
                          >
                            Return
                          </button>
                        )}
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {page.data && (
        <Pager
          label={`${title} pages`}
          limit={limit}
          offset={offset}
          total={page.data.total}
          change={setOffset}
        />
      )}
    </>
  );
}

export function AllocationReports() {
  const [search] = useSearchParams();
  const [person, setPerson] = useState({
    id: search.get("person_id") ?? "",
    name: "",
  });
  const [department, setDepartment] = useState({ id: "", name: "" });
  const [kind, setKind] = useState("current");
  const [format, setFormat] = useState("xlsx");
  const download = useDownload();
  const scope = params({
    person_id: person.id,
    department_id: department.id,
    view: kind,
  });
  return (
    <>
      <Link className="back-link" to="/people">
        Back to people
      </Link>
      <h1>Allocation reports</h1>
      <form
        className="inventory-form"
        onSubmit={(event) => {
          event.preventDefault();
          void download.download(
            `/allocations/report?format=${format}&${scope}`,
            `nexus-allocations.${format}`,
          );
        }}
      >
        <div className="field-grid">
          <label>
            Report
            <select
              value={kind}
              onChange={(event) => setKind(event.target.value)}
            >
              {Object.entries(reports).map(([option, title]) => (
                <option key={option} value={option}>
                  {title}
                </option>
              ))}
            </select>
          </label>
          <Selector
            label="Holder"
            path="/people?archived=all"
            value={person.id}
            selected={person.name}
            choose={(id, item) =>
              setPerson({ id, name: item ? itemLabel(item) : "" })
            }
          />
          <Selector
            label="Department"
            path="/people/references/departments?archived=all"
            value={department.id}
            selected={department.name}
            choose={(id, item) =>
              setDepartment({ id, name: item ? itemLabel(item) : "" })
            }
          />
          <label>
            Format
            <select
              value={format}
              onChange={(event) => setFormat(event.target.value)}
            >
              <option value="xlsx">XLSX</option>
              <option value="csv">CSV</option>
            </select>
          </label>
        </div>
        <div>
          <button disabled={!!download.pending}>
            Download allocation report
          </button>
        </div>
        {download.pending && <p role="status">{download.pending}</p>}
        {download.error && <p role="alert">{download.error}</p>}
      </form>
      <AllocationList key={scope} scope={scope} title="Report preview table" />
    </>
  );
}
