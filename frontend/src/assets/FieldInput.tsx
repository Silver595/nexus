import type { CategoryField } from "./api";

export function FieldInput({
  field,
  value,
  change,
}: {
  field: CategoryField;
  value: string;
  change: (value: string) => void;
}) {
  const { kind, rules, required } = field;
  return (
    <label>
      {field.label}
      {kind === "enum" || kind === "boolean" ? (
        <select
          required={required}
          value={value}
          onChange={(event) => change(event.target.value)}
        >
          <option value="">{required ? "Choose a value" : "None"}</option>
          {kind === "boolean" ? (
            <>
              <option value="true">Yes</option>
              <option value="false">No</option>
            </>
          ) : (
            rules.options.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))
          )}
        </select>
      ) : (
        <input
          required={required}
          type={
            kind === "date" ? "date" : kind === "integer" ? "number" : "text"
          }
          inputMode={kind === "decimal" ? "decimal" : undefined}
          step={kind === "integer" ? 1 : undefined}
          min={rules.minimum ?? undefined}
          max={rules.maximum ?? undefined}
          maxLength={kind === "text" ? (rules.max_length ?? 500) : undefined}
          pattern={
            kind === "decimal"
              ? String.raw`-?[0-9]{1,12}(.[0-9]{1,6})?`
              : undefined
          }
          value={value}
          onChange={(event) => change(event.target.value)}
        />
      )}
    </label>
  );
}
