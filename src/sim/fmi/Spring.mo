model Spring
  // Synthetic constrained thermal expansion with linear elastic reaction.
  input Real rise(unit="K");
  output Real force(unit="N");
  parameter Real expansion(unit="m/K")=0.001;
  parameter Real stiffness(unit="N/m")=1000;
equation
  force = stiffness*expansion*rise;
end Spring;
