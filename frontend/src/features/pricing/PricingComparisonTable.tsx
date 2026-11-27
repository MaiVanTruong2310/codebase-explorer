import { Fragment } from "react";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { COMPARISON_GROUPS, PLAN_SUMMARY } from "./pricingData";

/** Bảng ma trận so sánh đầy đủ 4 gói dịch vụ bọc trong .ce-table-scroll an toàn trên mobile. */
export function PricingComparisonTable() {
  return (
    <div className="ce-table-scroll" role="region" aria-label="Bảng so sánh chi tiết các gói dịch vụ">
      <table className="ce-table ce-mkt-matrix">
        <thead>
          <tr>
            <th scope="col">Tiêu chí</th>
            <th scope="col">{PLAN_SUMMARY.starter.name}</th>
            <th scope="col">{PLAN_SUMMARY.pro.name}</th>
            <th scope="col">{PLAN_SUMMARY.teams.name}</th>
            <th scope="col">{PLAN_SUMMARY.enterprise.name}</th>
          </tr>
        </thead>
        <tbody>
          {COMPARISON_GROUPS.map((group) => (
            <Fragment key={group.id}>
              <tr className="ce-mkt-matrix-group">
                <td colSpan={5}>{group.title}</td>
              </tr>
              {group.rows.map((row) => (
                <tr key={row.criterion}>
                  <th scope="row" className="ce-table-row-th">
                    {row.criterion}
                    {row.planned ? (
                      <>
                        {" "}
                        <PlannedTag />
                      </>
                    ) : null}
                  </th>
                  <td>{row.starter}</td>
                  <td>{row.pro}</td>
                  <td>{row.teams}</td>
                  <td>{row.enterprise}</td>
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}
