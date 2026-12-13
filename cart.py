from django.conf import settings

from .models import Product


class Cart:
    """Session-backed cart. Stores {product_id: quantity}."""

    def __init__(self, request):
        self.session = request.session
        self.data = self.session.setdefault(settings.CART_SESSION_KEY, {})

    def save(self):
        self.session[settings.CART_SESSION_KEY] = self.data
        self.session.modified = True

    def add(self, product, quantity=1):
        key = str(product.pk)
        self.data[key] = min(self.data.get(key, 0) + quantity, product.stock)
        self.save()

    def set_quantity(self, product, quantity):
        key = str(product.pk)
        if quantity <= 0 or product.stock == 0:
            self.data.pop(key, None)
        else:
            self.data[key] = min(quantity, product.stock)
        self.save()

    def remove(self, product):
        self.data.pop(str(product.pk), None)
        self.save()

    def clear(self):
        self.data.clear()
        self.save()

    def count(self):
        return sum(self.data.values())

    def items(self):
        products = Product.objects.in_bulk([int(k) for k in self.data])
        rows = []
        for pid, qty in list(self.data.items()):
            product = products.get(int(pid))
            if product is None:
                del self.data[pid]
                continue
            rows.append({"product": product, "quantity": qty, "subtotal": product.price * qty})
        self.save()
        return rows
