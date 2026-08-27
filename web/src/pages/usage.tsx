import type { Usage } from "../api";
import { useGet } from "../team";
import { Loaded, Page } from "../ui";

export function UsagePage() {
  const usage = useGet<Usage>("/usage", 30_000);
  return (
    <Page title="Usage" intro="This calendar month, in UTC.">
      <Loaded query={usage}>
        {(usage) => (
          <>
            <Total usage={usage} />
          </>
        )}
      </Loaded>
    </Page>
  );
}

function Total({ usage }: { usage: Usage }) {
  return (
    <section className="card">
      <p className="figure">{usage.tokens.toLocaleString()}</p>
      <p>
        tokens used{" "}
        {usage.limit === null
          ? "(no monthly limit)"
          : `of the ${usage.limit.toLocaleString()} allowed each month`}
      </p>
      {usage.limit !== null && (
        <meter aria-label="Share of the limit used" max={usage.limit || 1} value={usage.tokens} />
      )}
    </section>
  );
}
