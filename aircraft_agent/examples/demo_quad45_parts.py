"""見本の専用部品。寸法は mm、+Y が機首、Z は胴体の中心が 0。"""


def build_parts(ctx):
    h = ctx.params["antenna_height_mm"]
    for side, sx in (("r", 1), ("l", -1)):
        # 根元を胴体の中に入れて、浮かないようにする
        ctx.rod(f"antenna_{side}", (sx * 30, -80, 15), (sx * 42, -95, 30 + h), 5, material="black", part_type="antenna")
    ctx.box("battery_latch", (50, 14, 22), (0, -132, -3), material="orange", bevel=3)
