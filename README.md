# ShopNow — comparateur qualité/prix (MVP, usage personnel)

Une recherche, plusieurs boutiques (Amazon.fr, boutiques françaises Shopify/WooCommerce, et selon vos clés
gratuites : SHEIN, Alibaba, AliExpress, eBay, Google Shopping, Taobao/JD/Pinduoduo…), classées par
**rapport qualité/prix**, avec la photo publiée par la boutique qui vend le produit.

```bash
pip install -r requirements.txt
python -m playwright install chromium
python -m comparateur            # puis ouvrir http://127.0.0.1:5050
```
Sous Windows : double-cliquer sur `comparateur/Comparateur.bat`.

Clés optionnelles (toutes gratuites) : copier `comparateur/.env.example` en `comparateur/.env`.

Documentation complète : [comparateur/README.md](comparateur/README.md).

> MVP local, non destiné à être mis en ligne. La lecture de pages par le navigateur local (Amazon, SHEIN,
> Alibaba) est réservée à un usage personnel à faible volume ; les conditions de ces sites interdisent la
> collecte automatique. L'app ne contourne aucune vérification anti-robot.
