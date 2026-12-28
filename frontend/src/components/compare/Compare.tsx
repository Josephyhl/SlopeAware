import DemoCompare from "./DemoCompare";
import ModelCompare from "./ModelCompare";
import type { CompareProps } from "./setups";

export default function Compare(props: CompareProps) {
  if (props.services.model) return <ModelCompare {...props} />;
  return <DemoCompare {...props} />;
}
