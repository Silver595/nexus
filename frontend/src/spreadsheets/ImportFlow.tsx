import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { label, useCategories, useInventory } from "../assets/api";
import type { Page } from "../assets/api";
import { licenseFields } from "../licenses/model";
import { fields, peopleFields, useDownload, useTask } from "./api";
import type { Definition, ImportTarget, Job, Result, Sheet } from "./api";
import { Pager } from "./Pager";
import { WorkbookSettings } from "./WorkbookSettings";

type WorkingDraft = {
  definition: Definition;
  sheet: Sheet | null;
  sheetName: string;
  header: number;
  stage: string;
  dirty: boolean;
  selected: string[];
  worksheetDrafts: Record<string, Definition>;
};

function emptyDefinition(
  target: ImportTarget,
  worksheet: string,
  header_row: number,
): Definition {
  return {
    target,
    worksheet,
    header_row,
    mapping: {},
    default_category: null,
    category_aliases: {},
    skip_rows: [],
    match_codes: {},
    nexus_csv: false,
  };
}

function editableDefinition(
  definition: Job["configuration"],
): Definition | undefined {
  if (!definition) return undefined;
  const {
    target,
    worksheet,
    header_row,
    mapping,
    default_category,
    category_aliases,
    skip_rows,
    match_codes,
    nexus_csv,
    use_cached_values,
    exclude_columns,
    location_aliases,
    employee_aliases,
    model_aliases,
    vendor_aliases,
    approve_new_procurements,
    stock_mode,
    apply_assignments,
    preset_id,
    preset_revision,
  } = definition;
  return {
    target,
    worksheet,
    header_row,
    mapping,
    default_category,
    category_aliases,
    skip_rows,
    match_codes,
    nexus_csv,
    use_cached_values,
    exclude_columns,
    location_aliases,
    employee_aliases,
    model_aliases,
    vendor_aliases,
    approve_new_procurements,
    stock_mode,
    apply_assignments,
    preset_id,
    preset_revision,
  };
}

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
  const assets = target === "assets";
  const categories = useCategories(assets);
  const options = people
    ? peopleFields
    : target === "licenses"
      ? licenseFields
      : {
          ...fields,
          ...Object.fromEntries(
            categories.data?.flatMap((category) =>
              category.fields
                .filter((field) => !field.retired_at)
                .map((field) => [
                  `field.${field.key}`,
                  `Custom: ${field.label} (${field.key})`,
                ]),
            ) ?? [],
          ),
        };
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
  const [selected, setSelected] = useState(
    savedDraft?.selected ??
      job.configuration?.worksheets?.map((item) => item.worksheet) ??
      (job.sheets.length === 1 ? [sheetName] : []),
  );
  const [worksheetDrafts, setWorksheetDrafts] = useState(
    savedDraft?.worksheetDrafts ??
      Object.fromEntries(
        job.configuration?.worksheets?.map((item) => [item.worksheet, item]) ??
          [],
      ),
  );
  const [resultWorksheet, setResultWorksheet] = useState("");
  const [definition, setDefinition] = useState<Definition>(
    () =>
      savedDraft?.definition ??
      job.configuration?.worksheets?.[0] ??
      editableDefinition(job.configuration) ??
      emptyDefinition(target, sheetName, header),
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
        selected,
        worksheetDrafts,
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
    selected,
    worksheetDrafts,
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
      resultWorksheet,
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
          ...(resultWorksheet ? { worksheet: resultWorksheet } : {}),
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

  function getDefinition(worksheet: string) {
    return worksheet === definition.worksheet
      ? definition
      : worksheetDrafts[worksheet];
  }

  function change(
    patch: Partial<Definition>,
    worksheet = definition.worksheet,
  ) {
    if (worksheet === definition.worksheet)
      setDefinition((previous) => ({ ...previous, ...patch }));
    else
      setWorksheetDrafts((previous) => ({
        ...previous,
        [worksheet]: { ...previous[worksheet], ...patch },
      }));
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
      if (
        assets &&
        result.columns.some(
          (column) =>
            column.suggestion?.startsWith("field.") &&
            !(column.suggestion in options),
        )
      ) {
        await categories.refetch();
      }
      const stored = drafts.current.get(`${sheetName}:${header}`);
      const saved = getDefinition(sheetName);
      const mapping =
        stored ??
        (saved?.header_row === header && Object.keys(saved.mapping).length
          ? saved.mapping
          : Object.fromEntries(
              result.columns.flatMap((column) =>
                column.suggestion ? [[column.position, column.suggestion]] : [],
              ),
            ));
      if (definition.worksheet !== sheetName)
        setWorksheetDrafts((previous) => ({
          ...previous,
          [definition.worksheet]: definition,
        }));
      setDefinition({
        ...(saved?.header_row === header
          ? saved
          : emptyDefinition(target, sheetName, header)),
        ...selection,
        mapping,
      });
      setDirty(true);
      if (assets)
        setSelected((previous) => (previous.length ? previous : [sheetName]));
      setSheet(result);
    });
  }

  function validate() {
    void task.run("Validating rows against inventory…", async () => {
      const worksheets = assets ? selected.map(getDefinition) : [];
      if (
        assets &&
        (!worksheets.length ||
          worksheets.some((item) => !item || !Object.keys(item.mapping).length))
      ) {
        throw new Error(
          "Read and map columns for every selected worksheet, or exclude it.",
        );
      }
      const value = await request<Job>(
        `/imports/${job.id}/${assets ? "workbook-preview" : "preview"}`,
        {
          method: "POST",
          body: assets ? { worksheets } : definition,
        },
      );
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
          {assets && job.sheets.length > 1 && (
            <details open>
              <summary>Worksheets included in this import</summary>
              {job.sheets.map((item) => (
                <label className="check-control" key={item.name}>
                  <input
                    type="checkbox"
                    checked={selected.includes(item.name)}
                    disabled={item.empty || !!task.pending}
                    onChange={(event) => {
                      setSelected((previous) =>
                        event.target.checked
                          ? [...previous, item.name]
                          : previous.filter((name) => name !== item.name),
                      );
                      setDirty(true);
                    }}
                  />
                  {item.name}
                  {item.empty ? " (empty)" : ""}
                  {getDefinition(item.name) && " (mapping started)"}
                </label>
              ))}
            </details>
          )}
          {sheet && !staleSelection && (
            <>
              <details className="detail-section">
                <summary>Worksheet sample</summary>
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
              </details>
              <section className="detail-section">
                <h2>Column mapping</h2>
                <p>
                  Review suggested matches and explicitly ignore columns you do
                  not want to import.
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
                          {assets && <th scope="col">Mapping status</th>}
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
                                  definition.mapping[column.position] ??
                                  (definition.exclude_columns?.includes(
                                    column.position,
                                  )
                                    ? "__exclude"
                                    : "")
                                }
                                onChange={(event) => {
                                  const mapping = { ...definition.mapping };
                                  if (
                                    event.target.value &&
                                    event.target.value !== "__exclude"
                                  )
                                    mapping[column.position] =
                                      event.target.value;
                                  else delete mapping[column.position];
                                  drafts.current.set(
                                    `${sheetName}:${header}`,
                                    mapping,
                                  );
                                  const excluded = (
                                    definition.exclude_columns ?? []
                                  ).filter(
                                    (value) => value !== column.position,
                                  );
                                  if (event.target.value === "__exclude")
                                    excluded.push(column.position);
                                  change({
                                    mapping,
                                    exclude_columns: excluded,
                                    preset_id: null,
                                    preset_revision: null,
                                  });
                                }}
                              >
                                <option value="">
                                  {assets ? "Choose a field" : "Ignore"}
                                </option>
                                {assets && (
                                  <option value="__exclude">Ignore</option>
                                )}
                                {Object.entries(options).map(([key, value]) => (
                                  <option key={key} value={key}>
                                    {value}
                                  </option>
                                ))}
                              </select>
                            </td>
                            {assets && (
                              <td>
                                {definition.mapping[column.position]
                                  ? "Mapped"
                                  : definition.exclude_columns?.includes(
                                        column.position,
                                      )
                                    ? "Excluded"
                                    : "Review"}
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="inventory-form transfer-form">
                    {assets && (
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
                                {category.path || category.name}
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
                                    {category.path || category.name}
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
                    {assets && !csv && (
                      <label className="check-control">
                        <input
                          type="checkbox"
                          checked={definition.use_cached_values ?? false}
                          onChange={(event) =>
                            change({ use_cached_values: event.target.checked })
                          }
                        />
                        Use saved XLSX formula values, where present
                      </label>
                    )}
                    {assets && (
                      <WorkbookSettings
                        key={`${definition.worksheet}:${definition.header_row}`}
                        jobId={job.id}
                        sheet={sheet}
                        definition={definition}
                        change={change}
                        categories={categories.data ?? []}
                      />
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
              {(job.configuration.worksheets ?? [job.configuration])
                .map(
                  (item) => `${item.worksheet} (header row ${item.header_row})`,
                )
                .join(", ")}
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
            {!!job.configuration?.worksheets &&
              job.configuration.worksheets.length > 1 && (
                <label>
                  Source worksheet
                  <select
                    value={resultWorksheet}
                    onChange={(event) => {
                      setResultWorksheet(event.target.value);
                      setOffset(0);
                    }}
                  >
                    <option value="">All selected worksheets</option>
                    {job.configuration.worksheets.map((item) => (
                      <option key={item.worksheet}>{item.worksheet}</option>
                    ))}
                  </select>
                </label>
              )}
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
                        <th scope="col">Worksheet and row</th>
                        <th scope="col">
                          {people
                            ? "Person code"
                            : assets
                              ? "Asset code"
                              : "Entitlement reference"}
                        </th>
                        <th scope="col">Result</th>
                        <th scope="col">Review</th>
                        {!complete && <th scope="col">Skip</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {results.data.items.map((row) => {
                        const rowDefinition =
                          getDefinition(row.worksheet) ?? definition;
                        return (
                          <tr key={`${row.worksheet}:${row.source_row}`}>
                            <td>
                              {row.worksheet} · {row.source_row}
                            </td>
                            <td>{row.asset_code ?? "—"}</td>
                            <td>
                              {complete && row.category === "new"
                                ? "Created"
                                : complete && row.category === "update"
                                  ? "Updated"
                                  : people && row.category === "new"
                                    ? "New person"
                                    : target === "licenses" &&
                                        row.category === "new"
                                      ? "New entitlement"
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
                                  target={target}
                                />
                              )}
                              {!complete &&
                                assets &&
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
                                        rowDefinition.match_codes[
                                          row.source_row
                                        ] ?? ""
                                      }
                                      onChange={(event) => {
                                        const match_codes = {
                                          ...rowDefinition.match_codes,
                                        };
                                        if (event.target.value)
                                          match_codes[row.source_row] =
                                            event.target.value;
                                        else delete match_codes[row.source_row];
                                        change(
                                          { match_codes },
                                          rowDefinition.worksheet,
                                        );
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
                                  checked={rowDefinition.skip_rows.includes(
                                    row.source_row,
                                  )}
                                  onChange={(event) =>
                                    change(
                                      {
                                        skip_rows: event.target.checked
                                          ? [
                                              ...rowDefinition.skip_rows,
                                              row.source_row,
                                            ]
                                          : rowDefinition.skip_rows.filter(
                                              (number) =>
                                                number !== row.source_row,
                                            ),
                                      },
                                      rowDefinition.worksheet,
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
              <h2>Confirm import</h2>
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
                  {people ? "person" : assets ? "asset" : "entitlement"} updates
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
                {people
                  ? "View people directory"
                  : assets
                    ? "View asset inventory"
                    : "View licenses"}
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
  target,
}: {
  row: Result;
  target: ImportTarget;
  categories: Map<string, string>;
}) {
  const people = target === "people";
  const labels = people
    ? ({
        ...peopleFields,
        department_id: "Department",
        designation_id: "Designation",
        location_id: "Location",
      } as Record<string, string>)
    : target === "licenses"
      ? { ...licenseFields, product: "Software product" }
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
    if (typeof value === "object" && key === "stock_movement") {
      const movement = value as { after: number; delta: number };
      return `${movement.after} on hand (${movement.delta > 0 ? "+" : ""}${movement.delta})`;
    }
    if (typeof value === "object" && key === "assignment") {
      const assignment = value as {
        action: string;
        employee_code: string;
        date: string | null;
      };
      return `${label(assignment.action)} ${assignment.employee_code} · ${assignment.date ?? "Date unknown"}`;
    }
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
            : target === "licenses"
              ? "Proposed entitlement"
              : "Proposed asset"}
      </summary>
      <dl className="change-grid">
        {Object.entries(row.changes ?? {})
          .filter(
            ([key, value]) =>
              key !== "quantity_record" &&
              !["product_id", "product_revision"].includes(key) &&
              (row.before ? !people || key in row.before : value !== null),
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
