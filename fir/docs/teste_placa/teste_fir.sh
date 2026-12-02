#!/bin/sh
# Teste do FIR na placa, pela serial ou por ssh. Rodar na pasta do devmem:
#   cd ~/morphe && sh teste_fir.sh
# So depois de gravar o .sof com o FIR (morphe-up.sh): endereco sem componente
# trava o barramento.
cd "$(dirname "$0")" || exit 1
[ -x ./devmem ] || { echo "falta o ./devmem (rode o morphe-up.sh --deploy)"; exit 1; }

w() { ./devmem "$1" 32 "$2"; }
r() { ./devmem "$1"; }

H0=0xC0058000; H1=0xC0058004; H2=0xC0058008
X0=0xC0050000; X1=0xC0050004; X2=0xC0050008; X3=0xC005000C
X4=0xC0050010; X5=0xC0050014; X6=0xC0050018
Y_END="0xC0054000 0xC0054004 0xC0054008 0xC005400C 0xC0054010"
START=0xFF200180; DONE=0xFF200190; NTAPS=0xFF2001A0; NOUT=0xFF2001B0
SW=0xFF2001C0; STATUS=0xFF2001D0
FALHAS=0

dispara() {
    w $START 0
    w $START 1
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        [ "$(r $DONE)" = "0x00000001" ] && { echo "  done = 1"; return 0; }
        sleep 1
    done
    echo "  done nao subiu em 10 s (LEDR6..4 mostram o estado do fir_core)"
    return 1
}

confere() {
    nome=$1; shift
    ok=1
    for a in $Y_END; do
        esp=$1; shift
        v=$(r "$a")
        if [ "$v" = "$esp" ]; then
            echo "  $a = $v  ok"
        else
            echo "  $a = $v  ERRADO, esperado $esp"
            ok=0
        fi
    done
    w $START 0
    if [ $ok = 1 ]; then echo "==> $nome: PASSOU"; else echo "==> $nome: FALHOU"; FALHAS=$((FALHAS + 1)); fi
}

echo "== 1. Displays: olhe HEX3..HEX0 (1 s por palavra)"
for s in 1 2 3 4 5 0; do
    case $s in 1) p=LEnd;; 2) p=PrOC;; 3) p=GrAv;; 4) p=Erro;; 5) p=FIn;; 0) p=----;; esac
    echo "  status $s -> deve mostrar $p"
    w $STATUS $s
    sleep 1
done

echo
echo "== 2. Chaves: mexa nas SW nos proximos 10 s"
for _ in 1 2 3 4 5 6 7 8 9 10; do
    echo "  SW = $(r $SW)"
    sleep 1
done

echo
echo "== 3. FIR: h = 1, 2, 1   x = 3, 0, 2, 5, 1   esperado y = 3, 6, 5, 9, 13"
w $STATUS 2
w $H0 0x00010000; w $H1 0x00020000; w $H2 0x00010000
w $X0 0; w $X1 0
w $X2 0x00030000; w $X3 0; w $X4 0x00020000; w $X5 0x00050000; w $X6 0x00010000
w $NTAPS 3
w $NOUT 5
if dispara; then
    confere "FIR inteiro" 0x00030000 0x00060000 0x00050000 0x00090000 0x000D0000
else
    w $START 0; FALHAS=$((FALHAS + 1))
fi

echo
echo "== 4. FIR de novo, com fracao: h = 0.5, 0.5, 0.5   esperado y = 1.5, 1.5, 2.5, 3.5, 4"
w $H0 0x00008000; w $H1 0x00008000; w $H2 0x00008000
if dispara; then
    confere "FIR com fracao" 0x00018000 0x00018000 0x00028000 0x00038000 0x00040000
else
    w $START 0; FALHAS=$((FALHAS + 1))
fi

echo
if [ $FALHAS = 0 ]; then
    w $STATUS 5
    echo "TUDO CERTO: o FIR funciona na placa (HEX mostra FIn)"
else
    w $STATUS 4
    echo "$FALHAS teste(s) do FIR falharam (HEX mostra Erro): mande esta saida para a Julia"
fi
