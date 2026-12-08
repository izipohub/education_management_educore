import { describe, expect, it } from "vitest";
import { cellText, collectTables } from "@/core/export/tables";

function page(html: string) {
  const main = document.createElement("main");
  main.innerHTML = html;
  return main;
}

describe("export to Excel", () => {
  it("reads a cell: its export value, a field's value, or its text", () => {
    const row = page(`<table><tbody><tr>
      <td data-export="87.5%">87.5% <small>last year 80%</small></td>
      <td><input value="N$ 1,350.00"></td>
      <td>Lecture Room 1</td>
    </tr></tbody></table>`).querySelector("tr")!;
    expect(cellText(row.cells[0]!)).toBe("87.5%");
    expect(cellText(row.cells[1]!)).toBe("N$ 1,350.00");
    expect(cellText(row.cells[2]!)).toBe("Lecture Room 1");
  });

  it("takes each table on the page, named after its panel, without the buttons column", () => {
    const main = page(`
      <section><header><h2>My bookings</h2></header>
        <table><thead><tr><th>What</th><th>Status</th><th></th></tr></thead>
        <tbody><tr><td>Main Hall</td><td>Confirmed</td><td><button>Cancel</button></td></tr></tbody></table>
      </section>
      <div hidden><table><thead><tr><th>Ignored</th></tr></thead><tbody><tr><td>x</td></tr></tbody></table></div>
      <div hidden data-export-hidden><table><thead><tr><th>Name</th></tr></thead><tbody><tr><td>A card list</td></tr></tbody></table></div>`);
    const sheets = collectTables(main, "Bookings");
    expect(sheets).toEqual([
      { name: "My bookings", columns: ["What", "Status"], rows: [["Main Hall", "Confirmed"]] },
      { name: "Bookings", columns: ["Name"], rows: [["A card list"]] },
    ]);
  });
});

describe("return columns", () => {
  it("moves a column within bounds", async () => {
    const { move } = await import("@/modules/institution/returns");
    const cols = [
      { field: "a", heading: "A" },
      { field: "b", heading: "B" },
      { field: "c", heading: "C" },
    ];
    expect(move(cols, 1, -1).map((c) => c.field)).toEqual(["b", "a", "c"]);
    expect(move(cols, 2, 1)).toBe(cols);
    expect(move(cols, 0, -1)).toBe(cols);
  });
});
