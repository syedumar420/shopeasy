from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .cart import Cart
from .forms import CheckoutForm, RegisterForm
from .models import Order, OrderItem, Product

ORDER_FLOW = [Order.Status.PLACED, Order.Status.PROCESSING, Order.Status.SHIPPED, Order.Status.DELIVERED]


def _is_ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


def product_list(request):
    query = request.GET.get("q", "").strip()
    products = Product.objects.all()
    if query:
        products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
    return render(request, "store/product_list.html", {"products": products, "query": query})


def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug)
    return render(request, "store/product_detail.html", {"product": product})


def _parse_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def cart_detail(request):
    rows = Cart(request).items()
    total = sum((row["subtotal"] for row in rows), 0)
    return render(request, "store/cart.html", {"rows": rows, "total": total})


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    quantity = max(1, _parse_int(request.POST.get("quantity"), 1))
    cart = Cart(request)
    if product.stock < 1:
        ok, message = False, f"{product.name} is out of stock."
    else:
        cart.add(product, quantity)
        ok, message = True, f"Added {product.name} to your cart."

    if _is_ajax(request):
        return JsonResponse({"ok": ok, "message": message, "count": cart.count()})

    (messages.success if ok else messages.error)(request, message)
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = "/"
    return redirect(next_url)


@require_POST
def cart_update(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    Cart(request).set_quantity(product, _parse_int(request.POST.get("quantity"), 0))
    return redirect("store:cart")


@require_POST
def cart_remove(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    Cart(request).remove(product)
    return redirect("store:cart")


@transaction.atomic
def place_order(user, rows, data):
    """Check stock, create the order and its items, and reduce stock. Raises ValueError if stock is short."""
    products = Product.objects.select_for_update().in_bulk([row["product"].pk for row in rows])
    for row in rows:
        product = products[row["product"].pk]
        if product.stock < row["quantity"]:
            raise ValueError(f"Only {product.stock} of {product.name} left in stock.")

    order = Order.objects.create(
        user=user,
        full_name=data["full_name"],
        address=data["address"],
        phone=data["phone"],
    )
    total = 0
    for row in rows:
        product = products[row["product"].pk]
        quantity = row["quantity"]
        product.stock -= quantity
        product.save(update_fields=["stock"])
        OrderItem.objects.create(
            order=order,
            product=product,
            product_name=product.name,
            unit_price=product.price,
            quantity=quantity,
        )
        total += product.price * quantity

    order.total = total
    order.save(update_fields=["total"])
    return order


@login_required
def checkout(request):
    cart = Cart(request)
    rows = cart.items()
    if not rows:
        messages.info(request, "Your cart is empty.")
        return redirect("store:product_list")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            try:
                order = place_order(request.user, rows, form.cleaned_data)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("store:cart")
            cart.clear()
            messages.success(request, f"Order #{order.pk} placed. Thank you!")
            return redirect("store:order_detail", pk=order.pk)
    else:
        form = CheckoutForm(initial={"full_name": request.user.get_full_name()})

    total = sum((row["subtotal"] for row in rows), 0)
    return render(request, "store/checkout.html", {"form": form, "rows": rows, "total": total})


@login_required
def order_list(request):
    return render(request, "store/order_list.html", {"orders": request.user.orders.all()})


@login_required
def order_detail(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user)
    current = ORDER_FLOW.index(order.status) if order.status in ORDER_FLOW else -1
    steps = [(status.label, index <= current) for index, status in enumerate(ORDER_FLOW)]
    return render(request, "store/order_detail.html", {"order": order, "steps": steps})


def register(request):
    if request.user.is_authenticated:
        return redirect("store:product_list")
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome to ShopEasy!")
            return redirect("store:product_list")
    else:
        form = RegisterForm()
    return render(request, "store/register.html", {"form": form})
