"""Controlador mínimo (driver) do display OLED SSD1306 (I2C) da BitDogLab.

Segue a sequência de inicialização da folha de dados (datasheet) do SSD1306. Usa o
framebuf do MicroPython para desenhar texto e formas.
"""

import framebuf


class SSD1306_I2C(framebuf.FrameBuffer):
    def __init__(self, largura, altura, i2c, endereco=0x3C):
        self.largura = largura
        self.altura = altura
        self.i2c = i2c
        self.endereco = endereco
        self.paginas = altura // 8
        self.buffer = bytearray(self.paginas * largura)
        super().__init__(self.buffer, largura, altura, framebuf.MONO_VLSB)
        self._inicializar()

    def _comando(self, comando):
        self.i2c.writeto(self.endereco, bytes([0x80, comando]))

    def _inicializar(self):
        for comando in (
            0xAE,        # display desligado
            0x20, 0x00,  # endereçamento horizontal
            0x40,        # linha inicial 0
            0xA1,        # espelha horizontal
            0xA8, 0x3F,  # multiplex 64
            0xC8,        # espelha vertical
            0xD3, 0x00,  # deslocamento 0
            0xDA, 0x12,  # pinos COM
            0xD5, 0x80,  # relógio interno
            0xD9, 0xF1,  # pre-carga
            0xDB, 0x30,  # nível VCOMH
            0x81, 0xFF,  # contraste
            0xA4,        # mostra o conteúdo da RAM
            0xA6,        # normal (não invertido)
            0x8D, 0x14,  # bomba de carga ligada
            0xAF,        # display ligado
        ):
            self._comando(comando)
        self.fill(0)
        self.show()

    def show(self):
        for pagina in range(self.paginas):
            self._comando(0xB0 + pagina)
            self._comando(0x00)
            self._comando(0x10)
            inicio = pagina * self.largura
            self.i2c.writeto(
                self.endereco,
                b"\x40" + self.buffer[inicio:inicio + self.largura],
            )
