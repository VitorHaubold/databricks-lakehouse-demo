/** Shared empty and error states. Messages come from `describeError`, never from raw errors. */

export function NoData({ what }: { what: string }) {
  return (
    <div className="notice" role="status">
      <strong>No data yet</strong>
      <span>{what} fills in after the first pipeline run in this environment.</span>
    </div>
  );
}

export function Problem({ message }: { message: string }) {
  return (
    <div className="notice problem" role="alert">
      <strong>{message}</strong>
      <span>Check the connection panel and the settings named in the root .env.example.</span>
    </div>
  );
}
