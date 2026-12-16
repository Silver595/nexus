import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { label, useCategories, useInventory } from "../assets/api";
import type { Page } from "../assets/api";
import { fields, peopleFields, useDownload, useTask } from "./api";
import type { Definition, Job, Result, Sheet } from "./api";
import { Pager } from "./Pager";

type WorkingDraft = {
  definition: Definition;
  sheet: Sheet | null;
  sheetName: string;
  header: number;
  stage: string;
  dirty: boolean;
};

const resultNames = {
  new: "New asset",
  update: "Proposed update",
  unchanged: "Unchanged",
  conflict: "Conflict",
  invalid: "Invalid",
  skipped: "Skipped",
};

export function ImportFlow({ job, reload }: { job: Job; reload: () => void }) {
  const request = useInventory();
  const queries = useQueryClient();
  const target = job.target ?? "assets";
  const people = target === "people";
  const options = people ? peopleFields : fields;
  const categories = useCategories(!people);
  const savedDraft = queries.getQueryData<WorkingDraft>([
    "inventory",
    "import-drafts",
    job.id,
  ]);
  const task = useTask();
  const download = useDownload();
  const drafts = useRef(new Map<string, Record<number, string>>());
  const [sheetName, setSheetName] = useState(
    savedDraft?.sheetName ?? job.configuration?.worksheet ?? job.sheets[0].name,
  );
  const [header, setHeader] = useState(
    savedDraft?.header ??
      job.configuration?.header_row ??
      job.sheets[0].header_row,
  );
  const [sheet, setSheet] = useState<Sheet | null>(savedDraft?.sheet ?? null);
  const [stage, setStage] = useState(
    savedDraft?.stage ?? (job.status === "ready" ? "review" : "mapping"),
  );
  const [mode, setMode] = useState("strict");
  const [approve, setApprove] = useState(false);
  const [alias, setAlias] = useState("");
  const [aliasCategory, setAliasCategory] = useState("");
  const [dirty, setDirty] = useState(savedDraft?.dirty ?? false);
  const [definition, setDefinition] = useState<Definition>(
    () =>
      savedDraft?.definition ??
      job.configuration ?? {
        target,
        worksheet: sheetName,
        header_row: header,
        mapping: {},
        default_category: null,
        category_aliases: {},
        skip_rows: [],
        match_codes: {},
        nexus_csv: false,
      },
  );
  const [resultCategory, setResultCategory] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 30;
  const complete = job.status === "complete";
  const closed = complete || job.status === "expired";
  useEffect(() => {
    const key = ["inventory", "import-drafts", job.id];
    if (closed) {
      queries.removeQueries({ queryKey: key });
    } else {
      queries.setQueryData<WorkingDraft>(key, {
        definition,
        sheet,
        sheetName,
        header,
        stage,
        dirty,
      });
    }
  }, [
    closed,
    definition,
    dirty,
    header,
    job.id,
    queries,
    sheet,
    sheetName,
    stage,
  ]);

  useEffect(() => {
    if (closed || !dirty) return;
    function confirmLeave(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", confirmLeave);
    return () => window.removeEventListener("beforeunload", confirmLeave);
  }, [closed, dirty]);

  const showingReview = stage === "review" || complete;
  const staleSelection =
    definition.worksheet !== sheetName || definition.header_row !== header;
  const results = useQuery({
    queryKey: [
      "inventory",
      "imports",
      job.id,
      "rows",
      job.preview_token,
      job.status,
      resultCategory,
      offset,
    ],
    enabled: showingReview && (job.status === "ready" || complete),
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<Result>>(
        `/imports/${job.id}/rows?${new URLSearchParams({
          limit: String(limit),
          offset: String(offset),
          ...(resultCategory ? { category: resultCategory } : {}),
        })}`,
        { signal },
      ),
  });
  const categoriesById = new Map(
    categories.data?.map((category) => [category.id, category.name]),
  );
  const csv = job.filename.toLowerCase().endsWith(".csv");
  const totalReady =
    (job.counts.new ?? 0) + (approve ? (job.counts.update ?? 0) : 0);

  function change(patch: Partial<Definition>) {
    setDefinition((previous) => ({ ...previous, ...patch }));
    setDirty(true);
  }

  function record(value: Job) {
    queries.setQueryData(["inventory", "imports", job.id], value);
    void queries.invalidateQueries({ queryKey: ["inventory", "imports"] });
  }

  function inspect() {
    const selection = { worksheet: sheetName, header_row: header };
    void task.run("Reading worksheet…", async () => {
      const result = await request<Sheet>(`/imports/${job.id}/sheet`, {
        method: "POST",
        body: selection,
      });
      const stored = drafts.current.get(`${sheetName}:${header}`);
      const mapping =
        stored ??
        (definition.worksheet === sheetName &&
        definition.header_row === header &&
        Object.keys(definition.mapping).length
          ? definition.mapping
          : Object.fromEntries(
              result.columns.flatMap((column) =>
                column.suggestion ? [[column.position, column.suggestion]] : [],
              ),
            ));
      const changedSelection =
        selection.worksheet !== definition.worksheet ||
        selection.header_row !== definition.header_row;
      change({
        ...selection,
        mapping,
        ...(changedSelection ? { skip_rows: [], match_codes: {} } : {}),
      });
      setSheet(result);
    });
  }

  function validate() {
    void task.run("Validating rows against inventory…", async () => {
      const value = await request<Job>(`/imports/${job.id}/preview`, {
        method: "POST",
        body: definition,
      });
      record(value);
      setOffset(0);
      setResultCategory("");
      setDirty(false);
      setStage("review");
    });
  }

  function execute() {
    if (
      dirty ||
      !job.preview_token ||
      !window.confirm(`Apply this import to up to ${totalReady} ${target}?`)
    )
      return;
    void task.run(
      "Applying import. Awaiting database confirmation…",
      async () => {
        const value = await request<Job>(`/imports/${job.id}/execute`, {
          method: "POST",
          body: {
            preview_token: job.preview_token,
            mode,
            approve_updates: approve,
          },
        });
        record(value);
        void queries.invalidateQueries({ queryKey: ["inventory", target] });
        setOffset(0);
        setResultCategory("");
      },
    );
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{job.filename}</h1>
          <p>
            {complete
              ? "Import complete"
              : job.status === "expired"
                ? "Import closed"
                : showingReview
                  ? "Review import"
                  : "Select and map spreadsheet columns"}
          </p>
        </div>
        {!closed && (
          <button
            type="button"
            className="secondary"
            disabled={!!task.pending}
            onClick={() => {
              if (window.confirm("Discard this upload and its preview?"))
                void task.run("Discarding upload…", async () => {
                  record(
                    await request<Job>(`/imports/${job.id}/discard`, {
                      method: "POST",
                    }),
                  );
                });
            }}
          >
            Discard upload
          </button>
        )}
      </div>
      {task.pending && <p role="status">{task.pending}</p>}
      {task.error && (
        <p role="alert">
          {task.error}{" "}
          <button type="button" className="secondary" onClick={reload}>
            Check import status
          </button>
        </p>
      )}
      {job.status === "expired" && (
        <p>
          This upload was discarded or expired.{" "}
          <Link to={`/${target}/imports`}>Upload another spreadsheet</Link>.
        </p>
      )}
      {!closed && !showingReview && (
        <>
          <form
            className="inventory-toolbar"
            onSubmit={(event) => {
              event.preventDefault();
              inspect();
            }}
          >
            <label>
              Worksheet
              <select
                value={sheetName}
                disabled={!!task.pending}
                onChange={(event) => {
                  const selected = job.sheets.find(
                    (item) => item.name === event.target.value,
                  );
                  if (selected) {
                    setSheetName(selected.name);
                    setHeader(selected.header_row);
                  }
                }}
              >
                {job.sheets.map((item) => (
                  <option key={item.name}>{item.name}</option>
                ))}
              </select>
            </label>
            <label>
              Header row
              <input
                type="number"
                min={1}
                max={100}
                value={header || ""}
                required
                onChange={(event) => setHeader(Number(event.target.value))}
                disabled={!!task.pending}
              />
            </label>
            <button type="submit" disabled={!!task.pending}>
              Read columns
            </button>
          </form>
          {sheet && !staleSelection && (
            <>
              <section className="detail-section">
                <h2>Worksheet sample</h2>
                {sheet.sample.length ? (
                  <div
                    className="table-scroll"
                    role="region"
                    aria-label="Worksheet sample"
                    tabIndex={0}
                  >
                    <table>
                      <thead>
                        <tr>
                          {sheet.columns.map((column) => (
                            <th scope="col" key={column.position}>
                              {column.position}. {column.label || "Unnamed"}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {sheet.sample.slice(0, 5).map((cells, index) => (
                          <tr key={index}>
                            {sheet.columns.map((column) => (
                              <td key={column.position}>
                                {cells[column.position - 1] ?? "—"}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p>No data rows follow this header.</p>
                )}
              </section>
              <section className="detail-section">
                <h2>Column mapping</h2>
                <p>
                  Review the suggested matches. Columns set to Ignore will be
                  left out.
                </p>
                <fieldset className="transfer-fields" disabled={!!task.pending}>
                  <legend className="visually-hidden">Column mapping</legend>
                  <div
                    className="table-scroll mapping-table"
                    role="region"
                    aria-label="Column mappings"
                    tabIndex={0}
                  >
                    <table>
                      <thead>
                        <tr>
                          <th scope="col">Source column</th>
                          <th scope="col">Asset field</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sheet.columns.map((column) => (
                          <tr key={column.position}>
                            <th scope="row">
                              {column.position}. {column.label || "Unnamed"}
                              {column.duplicate && " (duplicate header)"}
                            </th>
                            <td>
                              <select
                                aria-label={`Map column ${column.position}`}
                                value={
                                  definition.mapping[column.position] ?? ""
                                }
                                onChange={(event) => {
                                  const mapping = { ...definition.mapping };
                                  if (event.target.value)
                                    mapping[column.position] =
                                      event.target.value;
                                  else delete mapping[column.position];
                                  drafts.current.set(
                                    `${sheetName}:${header}`,
                                    mapping,
                                  );
                                  change({ mapping });
                                }}
                              >
                                <option value="">Ignore</option>
                                {Object.entries(options).map(([key, value]) => (
                                  <option key={key} value={key}>
                                    {value}
                                  </option>
                                ))}
                              </select>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="inventory-form transfer-form">
                    {!people && (
                      <>
                        <label>
                          Default category for new rows with no category
                          <select
                            value={definition.default_category ?? ""}
                            onChange={(event) =>
                              change({
                                default_category: event.target.value || null,
                              })
                            }
                          >
                            <option value="">No default category</option>
                            {categories.data?.map((category) => (
                              <option key={category.id} value={category.id}>
                                {category.name}
                              </option>
                            ))}
                          </select>
                        </label>
                        {categories.isError && (
                          <p role="alert">
                            Could not load categories.{" "}
                            <button onClick={() => void categories.refetch()}>
                              Retry
                            </button>
                          </p>
                        )}
                        {categories.data?.length === 0 && (
                          <p>
                            <Link to="/categories">Create a category</Link>{" "}
                            before importing new assets.
                          </p>
                        )}
                        <details>
                          <summary>Map category names from the file</summary>
                          <div className="inventory-toolbar">
                            <label>
                              Source category
                              <input
                                maxLength={80}
                                value={alias}
                                onChange={(event) =>
                                  setAlias(event.target.value)
                                }
                              />
                            </label>
                            <label>
                              Existing category
                              <select
                                value={aliasCategory}
                                onChange={(event) =>
                                  setAliasCategory(event.target.value)
                                }
                              >
                                <option value="">Choose a category</option>
                                {categories.data?.map((category) => (
                                  <option key={category.id} value={category.id}>
                                    {category.name}
                                  </option>
                                ))}
                              </select>
                            </label>
                            <button
                              type="button"
                              className="secondary"
                              disabled={!alias.trim() || !aliasCategory}
                              onClick={() => {
                                change({
                                  category_aliases: {
                                    ...definition.category_aliases,
                                    [alias.trim()]: aliasCategory,
                                  },
                                });
                                setAlias("");
                              }}
                            >
                              Add category mapping
                            </button>
                          </div>
                          {Object.entries(definition.category_aliases).map(
                            ([from, to]) => (
                              <p key={from}>
                                {from} maps to{" "}
                                {categoriesById.get(to) ??
                                  "unavailable category"}{" "}
                                <button
                                  className="secondary"
                                  type="button"
                                  aria-label={`Remove category mapping for ${from}`}
                                  onClick={() => {
                                    const aliases = {
                                      ...definition.category_aliases,
                                    };
                                    delete aliases[from];
                                    change({ category_aliases: aliases });
                                  }}
                                >
                                  Remove
                                </button>
                              </p>
                            ),
                          )}
                        </details>
                      </>
                    )}
                    {people && (
                      <p>
                        Use active department and designation names, and full
                        location paths. Blank cells preserve existing values.
                      </p>
                    )}
                    {csv && (
                      <label className="check-control">
                        <input
                          type="checkbox"
                          checked={definition.nexus_csv}
                          onChange={(event) =>
                            change({ nexus_csv: event.target.checked })
                          }
                        />
                        Restore escaped text in a CSV exported from NEXUS
                      </label>
                    )}
                    <div>
                      <button
                        onClick={validate}
                        type="button"
                        disabled={!Object.keys(definition.mapping).length}
                      >
                        Validate preview
                      </button>
                    </div>
                  </div>
                </fieldset>
              </section>
            </>
          )}
        </>
      )}
      {showingReview && (complete || job.status === "ready") && (
        <>
          {job.configuration && (
            <p>
              Worksheet {job.configuration.worksheet}, header row{" "}
              {job.configuration.header_row}
            </p>
          )}
          <dl className="detail-grid count-grid">
            {(complete
              ? [
                  "total",
                  "created",
                  "updated",
                  "unchanged",
                  "skipped",
                  "failed",
                ]
              : [
                  "total",
                  "new",
                  "update",
                  "unchanged",
                  "conflict",
                  "invalid",
                  "skipped",
                ]
            ).map((key) => (
              <div key={key}>
                <dt>
                  {complete
                    ? label(key)
                    : (resultNames[key as keyof typeof resultNames] ??
                      label(key))}
                </dt>
                <dd>{job.counts[key] ?? 0}</dd>
              </div>
            ))}
          </dl>
          <div className="inventory-toolbar review-toolbar">
            <label>
              Show rows
              <select
                value={resultCategory}
                onChange={(event) => {
                  setResultCategory(event.target.value);
                  setOffset(0);
                }}
              >
                <option value="">All rows</option>
                {Object.entries(resultNames).map(([key, value]) => (
                  <option key={key} value={key}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="secondary"
              disabled={!!download.pending}
              onClick={() =>
                void download.download(
                  `/imports/${job.id}/errors`,
                  "nexus-import-errors.csv",
                )
              }
            >
              Download error report
            </button>
            {!complete && (
              <button
                className="secondary"
                type="button"
                disabled={!!task.pending}
                onClick={() => setStage("mapping")}
              >
                Edit mapping
              </button>
            )}
            {!complete && (
              <button
                className="secondary"
                type="button"
                disabled={!!task.pending}
                onClick={validate}
              >
                Revalidate preview
              </button>
            )}
          </div>
          {download.pending && <p role="status">{download.pending}</p>}
          {download.error && <p role="alert">{download.error}</p>}
          {!complete && dirty && (
            <p role="status">
              Revalidate the preview to apply your review choices.
            </p>
          )}
          {results.isPending && <p role="status">Loading rows…</p>}
          {results.isError && (
            <p role="alert">
              {results.error.message}{" "}
              <button onClick={() => void results.refetch()}>Retry rows</button>
            </p>
          )}
          {results.data &&
            (results.data.items.length ? (
              <>
                <div
                  className="table-scroll"
                  role="region"
                  aria-label="Import result rows"
                  tabIndex={0}
                >
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Row</th>
                        <th scope="col">
                          {people ? "Person code" : "Asset code"}
                        </th>
                        <th scope="col">Result</th>
                        <th scope="col">Review</th>
                        {!complete && <th scope="col">Skip</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {results.data.items.map((row) => (
                        <tr key={row.source_row}>
                          <td>{row.source_row}</td>
                          <td>{row.asset_code ?? "—"}</td>
                          <td>
                            {complete && row.category === "new"
                              ? "Created"
                              : complete && row.category === "update"
                                ? "Updated"
                                : people && row.category === "new"
                                  ? "New person"
                                  : resultNames[row.category]}
                          </td>
                          <td>
                            {row.reason && (
                              <p>
                                {row.field
                                  ? `${options[row.field] ?? label(row.field)}: `
                                  : ""}
                                {row.reason}
                              </p>
                            )}
                            {row.changes && (
                              <ChangeDetails
                                row={row}
                                categories={categoriesById}
                                people={people}
                              />
                            )}
                            {!complete &&
                              !people &&
                              ["new", "invalid", "conflict"].includes(
                                row.category,
                              ) && (
                                <label className="manual-match">
                                  Match by existing asset code
                                  <input
                                    maxLength={64}
                                    aria-label={`Match row ${row.source_row} by existing asset code`}
                                    disabled={!!task.pending}
                                    value={
                                      definition.match_codes[row.source_row] ??
                                      ""
                                    }
                                    onChange={(event) => {
                                      const match_codes = {
                                        ...definition.match_codes,
                                      };
                                      if (event.target.value)
                                        match_codes[row.source_row] =
                                          event.target.value;
                                      else delete match_codes[row.source_row];
                                      change({ match_codes });
                                    }}
                                  />
                                </label>
                              )}
                          </td>
                          {!complete && (
                            <td>
                              <input
                                type="checkbox"
                                aria-label={`Skip row ${row.source_row}`}
                                disabled={!!task.pending}
                                checked={definition.skip_rows.includes(
                                  row.source_row,
                                )}
                                onChange={(event) =>
                                  change({
                                    skip_rows: event.target.checked
                                      ? [
                                          ...definition.skip_rows,
                                          row.source_row,
                                        ]
                                      : definition.skip_rows.filter(
                                          (number) => number !== row.source_row,
                                        ),
                                  })
                                }
                              />
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager
                  offset={offset}
                  limit={limit}
                  total={results.data.total}
                  change={setOffset}
                  label="Import row pages"
                />
              </>
            ) : (
              <p>No rows match this view.</p>
            ))}
          {!complete && (
            <form
              className="inventory-form transfer-form detail-section"
              onSubmit={(event) => {
                event.preventDefault();
                execute();
              }}
            >
              <label>
                Import mode
                <select
                  value={mode}
                  onChange={(event) => setMode(event.target.value)}
                  disabled={!!task.pending}
                >
                  <option value="strict">Strict import</option>
                  <option value="valid">Import valid rows</option>
                </select>
              </label>
              <p>
                {mode === "strict"
                  ? "Every unskipped row must pass validation before records are saved."
                  : "Rejected and unapproved rows will be listed in the results."}
              </p>
              {!!job.counts.update && (
                <label className="check-control">
                  <input
                    type="checkbox"
                    checked={approve}
                    disabled={!!task.pending}
                    onChange={(event) => setApprove(event.target.checked)}
                  />
                  Approve {job.counts.update} existing{" "}
                  {people ? "person" : "asset"} updates
                </label>
              )}
              <div>
                <button
                  disabled={dirty || !!task.pending || !job.preview_token}
                >
                  Apply import
                </button>
              </div>
            </form>
          )}
          {complete && (
            <p>
              <Link to={`/${target}`}>
                {people ? "View people directory" : "View asset inventory"}
              </Link>
            </p>
          )}
        </>
      )}
    </>
  );
}

function ChangeDetails({
  row,
  categories,
  people,
}: {
  row: Result;
  people: boolean;
  categories: Map<string, string>;
}) {
  const labels = people
    ? ({
        ...peopleFields,
        department_id: "Department",
        designation_id: "Designation",
        location_id: "Location",
      } as Record<string, string>)
    : fields;
  const display = (key: string, value: unknown) => {
    if (value === null || value === undefined) return "—";
    if (key === "category_id")
      return categories.get(String(value)) ?? String(value);
    if (Array.isArray(value))
      return (
        value
          .map(
            (item) =>
              `${fields[item.identifier_type] ?? item.identifier_type} ${item.slot}: ${item.identifier_value}`,
          )
          .join("\n") || "—"
      );
    if (typeof value === "object")
      return (
        Object.entries(value)
          .map(([name, entry]) => `${fields[`spec.${name}`] ?? name}: ${entry}`)
          .join("\n") || "—"
      );
    return String(value);
  };
  return (
    <details>
      <summary>
        {row.before
          ? "Before and after"
          : people
            ? "Proposed person"
            : "Proposed asset"}
      </summary>
      <dl className="change-grid">
        {Object.entries(row.changes ?? {})
          .filter(([key, value]) =>
            row.before ? !people || key in row.before : value !== null,
          )
          .map(([key, value]) => (
            <div key={key}>
              <dt>{labels[key] ?? label(key)}</dt>
              {row.before && <dd>Before: {display(key, row.before[key])}</dd>}
              <dd>
                {row.before ? "After: " : ""}
                {display(key, value)}
              </dd>
            </div>
          ))}
      </dl>
    </details>
  );
}
