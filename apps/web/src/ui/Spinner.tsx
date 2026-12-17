export const Spinner = ({ label = "Loading" }: { label?: string }) => (
  <span className="spinner" role="progressbar" aria-label={label} />
);

export function PageSpinner() {
  return (
    <div className="center-page">
      <Spinner />
    </div>
  );
}
