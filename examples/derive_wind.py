#!/usr/bin/env python3
"""Deriva velocidad y dirección meteorológica desde u/v.

u: componente positiva hacia el este; v: positiva hacia el norte.
La dirección indica DESDE dónde viene el viento, grados desde norte en sentido horario.
Para calma, la dirección es None.
"""
import argparse, math, json

def derive(u: float, v: float, calm_threshold: float = 0.05):
    speed = math.hypot(u, v)
    direction_from = None if speed < calm_threshold else (270.0 - math.degrees(math.atan2(v, u))) % 360.0
    return {'u_m_s':u,'v_m_s':v,'speed_m_s':speed,'direction_from_deg':direction_from,'calm_threshold_m_s':calm_threshold}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--u',type=float,required=True)
    p.add_argument('--v',type=float,required=True)
    p.add_argument('--calm-threshold',type=float,default=0.05)
    a=p.parse_args()
    print(json.dumps(derive(a.u,a.v,a.calm_threshold),ensure_ascii=False,indent=2))
if __name__=='__main__': main()
