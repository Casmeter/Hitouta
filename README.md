# hitouta

给出一段声音材料，生成日语五十音utau样本。

喵？（把喵叫、打击音、或者任何音色拖到这里）

## 桌面版

双击 `hitouta.bat`。第一次如果缺依赖会自动安装，之后再双击就会直接打开窗口。

打开音频或用示例喵叫生成五十音，点格子可以详细编辑，再导出 UTAU 声库。
这个UTAU包没有frq和oto文件，可以丢utau（不是openUtau）自己生成一下

没有 Python环境or要拷到别的电脑用：运行 `pack.bat`，等它打好包，把 `dist\hitouta\` 整个文件夹拷走，双击里面的 `hitouta.exe`。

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


代码由cursorAI生成
