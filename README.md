# hitouta

给出一段声音材料，生成日语五十音utau样本。

喵？（把喵叫、打击音、或者任何音色拖到这里）
不建议太短也不建议音频内变化过多

## 桌面版

双击 `hitouta.bat`。第一次如果缺依赖会自动安装，之后再双击就会直接打开窗口。也可以把 wav 拖到这个 bat 上。

打开音频或用示例喵叫生成五十音。上面是声纹频谱，点格子进右边：剪裁、音高；あいうえお以外可以从已生成的五十音里选一个当辅音，再调长度和过渡。再导出 UTAU 声库。

没有 Python、要拷到别的电脑用：运行 `pack.bat`，等它打好包，把 `dist\hitouta\` 整个文件夹拷走，双击里面的 `hitouta.exe`。

## 网页版

```bash
python app.py
```

打开 http://127.0.0.1:8787

## 命令行

```bash
python __main__.py bake 材料.wav --out bank
python __main__.py say あいうえお 材料.wav --out phrase.wav
```

UTAU：把导出的 **hitouta** 文件夹放进 `voice` 目录，路径尽量全英文。原音设定编码选 Shift_JIS，再生成 frq。

代码由cursorAI生成
