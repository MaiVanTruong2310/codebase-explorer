import { Badge } from "../../components/ui/Badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { CodeBlock } from "../../components/ui/CodeBlock";
import { CheckIcon } from "../../components/ui/Icons";
import { Tabs } from "../../components/ui/Tabs";
import { WORKFLOW_STEPS } from "./homeData";

/** Khối quy trình 3 bước sử dụng Tabs WAI-ARIA. */
export function WorkflowTabs() {
  const tabItems = WORKFLOW_STEPS.map((step) => ({
    id: step.id,
    label: step.label,
    badge: (
      <Badge variant="neutral" size="sm" mono>
        {step.badge}
      </Badge>
    ),
    content: (
      <Card variant="muted" padding="md">
        <div className="site-grid site-grid--2 ce-align-start">
          <div className="site-stack">
            <CardHeader>
              <CardTitle as="h3">{step.title}</CardTitle>
              <CardDescription>{step.description}</CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="ce-compare-list">
                {step.bullets.map((bullet) => (
                  <li key={bullet} className="ce-compare-item">
                    <span className="ce-compare-icon ce-icon-success">
                      <CheckIcon size={16} />
                    </span>
                    <span>{bullet}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </div>

          <CodeBlock
            code={step.code}
            language={step.language}
            filename={step.filename}
          />
        </div>
      </Card>
    ),
  }));

  return (
    <Tabs
      items={tabItems}
      defaultValue={WORKFLOW_STEPS[0].id}
      ariaLabel="Quy trình 3 bước phân tích mã nguồn"
      variant="pill"
    />
  );
}
