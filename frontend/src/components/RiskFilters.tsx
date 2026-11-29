const STORES = ["CA_1", "CA_2", "CA_3", "CA_4", "TX_1", "TX_2", "TX_3", "WI_1", "WI_2", "WI_3"];
const LEVELS = ["high", "medium", "low"];

type Props = { store?: string; item?: string; level?: string };

/** A plain GET form: the filters live in the query string, so a filtered view can be linked. */
export function RiskFilters({ store, item, level }: Props) {
  return (
    <form className="filters" method="get" action="/risk">
      <label>
        Store
        <select name="store" defaultValue={store ?? ""}>
          <option value="">All stores</option>
          {STORES.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
          {store && !STORES.includes(store) ? <option value={store}>{store}</option> : null}
        </select>
      </label>
      <label>
        Item
        <input name="item" defaultValue={item ?? ""} placeholder="FOODS_3_090" spellCheck={false} />
      </label>
      <label>
        Level
        <select name="level" defaultValue={level ?? ""}>
          <option value="">All levels</option>
          {LEVELS.map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
          {level && !LEVELS.includes(level) ? <option value={level}>{level}</option> : null}
        </select>
      </label>
      <button className="btn" type="submit">
        Apply
      </button>
    </form>
  );
}
