(* Sala controlada: temperatura e pressao diferencial, com o processo simulado
   dentro do proprio CLP. Escalas: temperatura em 0,1 grau C, pressao em 0,1 Pa. *)
PROGRAM Sala
VAR
  SP_Temp      AT %QW0 : INT := 220;   (* setpoint de temperatura: 22,0 C *)
  SP_Pressao   AT %QW1 : INT := 150;   (* setpoint de pressao: 15,0 Pa *)
  PV_Temp      AT %QW2 : INT := 220;   (* temperatura medida *)
  PV_Pressao   AT %QW3 : INT := 150;   (* pressao diferencial medida *)
  Ventilador   AT %QW4 : INT := 50;    (* 0 a 100 % *)
  Resfriamento AT %QW5 : INT := 50;    (* 0 a 100 % *)
  Alarme       AT %QX0.0 : BOOL := FALSE;
END_VAR
VAR
  temp      : REAL := 22.0;
  pressao   : REAL := 15.0;
  integral  : REAL := 50.0;
  erro      : REAL;
  resf      : REAL;
  vent      : REAL;
END_VAR
  (* Limites de engenharia dos setpoints *)
  SP_Temp    := LIMIT(150, SP_Temp, 350);
  SP_Pressao := LIMIT(0, SP_Pressao, 300);

  (* Controle PI de temperatura; ciclo de 100 ms *)
  erro     := temp - INT_TO_REAL(SP_Temp) / 10.0;
  integral := LIMIT(0.0, integral + erro * 0.2, 100.0);
  resf     := LIMIT(0.0, integral + erro * 20.0, 100.0);
  (* Pressao em malha aberta: 0,3 Pa por % de ventilador *)
  vent     := LIMIT(0.0, INT_TO_REAL(SP_Pressao) / 3.0, 100.0);

  (* Processo: sem resfriamento a sala tende a 40 C; com 100 %, a 4 C *)
  temp    := temp + ((40.0 - 0.36 * resf) - temp) * 0.005;
  pressao := pressao + (0.3 * vent - pressao) * 0.02;

  Resfriamento := REAL_TO_INT(resf);
  Ventilador   := REAL_TO_INT(vent);
  PV_Temp      := REAL_TO_INT(temp * 10.0);
  PV_Pressao   := REAL_TO_INT(pressao * 10.0);
  Alarme       := (PV_Temp > 270) OR (PV_Temp < 180) OR (PV_Pressao < 100);
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK task0(INTERVAL := T#100ms, PRIORITY := 0);
    PROGRAM instance0 WITH task0 : Sala;
  END_RESOURCE
END_CONFIGURATION
