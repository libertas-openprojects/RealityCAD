model Heat
  // Synthetic normalized bar. Energy balance C dT/dt = P - G T - F v.
  input Real force(unit="N");
  output Real rise(unit="K", start=0, fixed=true);
  parameter Real capacity(unit="J/K")=10;
  parameter Real power(unit="W")=10;
  parameter Real conductance(unit="W/K")=1;
  parameter Real speed(unit="m/s")=0.1;
equation
  capacity*der(rise) = power - conductance*rise - speed*force;
end Heat;
