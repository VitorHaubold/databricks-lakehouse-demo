import { describe, expect, it } from "vitest";
import { isTableNotFound } from "./problems";

describe("isTableNotFound", () => {
  it("is true for a Databricks table-or-view-not-found error", () => {
    const error = new Error(
      "[TABLE_OR_VIEW_NOT_FOUND] The table or view `prod_supply_chain`.`x`.`y` cannot be found.",
    );
    expect(isTableNotFound(error)).toBe(true);
  });

  it("is false for other failures and for values that are not errors", () => {
    expect(isTableNotFound(new Error("Databricks API /x failed (HTTP 403)"))).toBe(false);
    expect(isTableNotFound(new Error("fetch failed"))).toBe(false);
    expect(isTableNotFound("TABLE_OR_VIEW_NOT_FOUND")).toBe(false);
  });
});
