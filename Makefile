PYTHON = python 
MANAGE = manage.py


run:
	$(PYTHON) $(MANAGE) runserver

shell:
	$(PYTHON) $(MANAGE) shell_plus --ipython
