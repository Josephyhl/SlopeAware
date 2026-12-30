import DemoCompare from "./DemoCompare";
import ModelCompare from "./ModelCompare";
import PhysicsCompare from "./PhysicsCompare";
import type { CompareProps } from "./setups";

export default function Compare(props: CompareProps) {
  if (!props.services.model) return <DemoCompare {...props} />;
  return (
    <div className="space-y-4">
      {props.engineSwitch}
      {props.sim ? <PhysicsCompare {...props} sim={props.sim} /> : <ModelCompare {...props} />}
    </div>
  );
}
